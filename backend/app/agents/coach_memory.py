"""Rolling coach memory compaction.

Compacts the user's most recent closed coach session into a per-context
digest stored in `coach_memory`. The digest is injected into every
subsequent coach turn (see `agents.coach._build_system`) so the coach
has visible recall across sessions.

Model: Haiku 4.5 — cheap-summarisation tier (CLAUDE.md cost routing).
Pinned via the prompt_templates.model column seeded in migration 0067.

Compaction is inline on session close. Failures must NOT block the
close path: callers wrap this in try/except (see
`backend.app.api.coach.close_session`). A failed compaction leaves the
prior digest intact; the next session close retries from scratch.
"""
from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.agents import (
    BudgetExceeded,
    LLMError,
    _extract_json,
    _wrap_user_data,
    call,
    get_prompt,
)
from app.models.account import Account
from app.models.coach_memory import CoachMemory, CoachMemoryEntry
from app.models.coach_session import CoachSession

log = logging.getLogger(__name__)

# Sentinel context for the cross-context core-facts digest (C-P1-9,
# Batch 8). Lives in the same coach_memory table — the unique
# (account_id, context) index supports it as-is, and `_ALLOWED_CONTEXTS`
# in api/coach.py doesn't include it, so no session can ever be created
# in this context.
_CORE_CONTEXT = "_core"

# Cap on user-turn content fed to the compactor. Tail of the session
# (most recent 20 turns) is the value-dense end; pre-cap full
# transcripts can push the prompt past Haiku's cost-effective range.
_MAX_USER_TURNS = 20
# Per-turn character cap so a single long paste doesn't dominate the
# prompt. ~1.5k chars ≈ ~400 tokens — enough for a paragraph, not for
# a whole CV.
_MAX_TURN_CHARS = 1500

# Output ceiling for the compactor. Was 1500 (set in 0162 as "headroom over
# the v1 1200 for the extra ~150-word core section") — measured against
# production 2026-08-21 and found ALREADY exceeded: the largest live context
# digest was 4,727 chars (~1,181 tokens) and its core row 1,642 chars (~410),
# so a combined ~1,600-token response was being cut at 1,500 on every close.
# The digest is fully rewritten and regrown each time, so it only climbs.
# Raised with real headroom; Haiku 4.5, once per session close, so the cost is
# noise. Truncation is now also *handled* rather than silently absorbed — see
# the `meta["truncated"]` guard in compact_coach_memory.
_COMPACT_MAX_TOKENS = 3000


def _serialise_session_for_compact(session: CoachSession, from_message: int = 0) -> str:
    """Render the closed session as compact context for the
    compactor: focus_notes + last N user turns (trimmed) + synthesis
    JSON if present. We deliberately exclude assistant turns — they
    are LLM-generated paraphrase, and re-folding them into a memory
    digest amplifies drift. The candidate's own words are the signal.

    ``from_message`` skips the first N entries of ``messages``: a session
    resumed after an earlier fold is refolded from its watermark, so turns
    already in memory are not sent again (migration 0224). focus_notes belong
    to the first fold only.
    """
    parts: list[str] = []
    focus = (session.focus_notes or "").strip()
    if focus and from_message == 0:
        parts.append(f"focus_notes: {focus[:500]}")

    user_turns: list[str] = []
    for m in (session.messages or [])[from_message:]:
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        content = m.get("content")
        if not isinstance(content, str):
            continue
        text = content.strip()
        if not text:
            continue
        if len(text) > _MAX_TURN_CHARS:
            text = text[:_MAX_TURN_CHARS] + " …[truncated]"
        user_turns.append(text)
    user_turns = user_turns[-_MAX_USER_TURNS:]

    if user_turns:
        parts.append("user turns (oldest to newest):")
        for i, t in enumerate(user_turns, 1):
            parts.append(f"{i}. {t}")

    synthesis = session.synthesis
    if synthesis:
        # Synthesis JSON is the densest summary of the session — fold
        # it in verbatim so themes / commitments / direction names
        # flow into the digest without re-derivation.
        try:
            parts.append("synthesis:")
            parts.append(json.dumps(synthesis, ensure_ascii=False)[:3000])
        except (TypeError, ValueError):
            pass

    return "\n\n".join(parts)


# ── Entry-based memory (migration 0193) ──────────────────────────────────────
# Per-layer character budgets. The prompt states them; this module GUARANTEES
# them — the model is asked to consolidate, never trusted to have done it.
#
# Modelled on Hermes Agent (MEMORY.md 2,200 chars / USER.md 1,375). Ours run a
# little larger because their MEMORY.md holds dev-environment notes while this
# holds months of career history. Combined ~4,500 chars ≈ 1,125 tokens, well
# inside _COMPACT_MAX_TOKENS, so truncation is now the rare backstop rather than
# the routine outcome it had become.
_CORE_BUDGET_CHARS = 1500
_CONTEXT_BUDGET_CHARS = 3000

# Seeded by 0193 under a NEW kind. The old `coach_memory_compact` kind (the
# sentinel-based v2 body) was kept through that rollout and retired in 0223.
_OPS_PROMPT_KIND = "coach_memory_compact_ops"
# Seeded by 0229: the same operations contract plus the closing commitment, for
# the explicit close paths (see agents/coach_wrapup.py). The daily sweep keeps
# the operations-only kind: an idle session has no closing commitment.
_WRAPUP_PROMPT_KIND = "coach_session_wrapup"
# The wrap-up answer carries a commitment (4 fields, <= 300 chars each) on top
# of the operations, so it gets that much more room.
_WRAPUP_MAX_TOKENS = _COMPACT_MAX_TOKENS + 500

_VALID_OPS = {"add", "replace", "remove"}
_VALID_LAYERS = {"core", "context"}


class CompactionRefused(LLMError):
    """The compactor's operations were still over budget after the one
    consolidation retry, so nothing was written. Raised (rather than returning
    quietly) so callers can count it as a failed fold and the daily sweep can
    retry it — see `record_fold_failure`."""


# ── Fold watermark (migration 0224) ──────────────────────────────────────────
# A session is folded when it is closed OR idle this long. Sessions are rarely
# closed explicitly: `/coach/sessions/current` hands the same open session back
# on every visit, so without the idle rule a user who simply leaves is never
# remembered.
FOLD_IDLE_HOURS = 24
# Failed folds (LLM error, or still over budget) are retried by the daily sweep
# up to this many times, then left alone. A budget refusal doesn't count.
MAX_FOLD_FAILURES = 3
# Per-run cap so one cron run can't turn into an unbounded LLM bill.
FOLD_SWEEP_LIMIT = 200


def _message_count(session: CoachSession) -> int:
    return len(session.messages or [])


def fold_is_due(session: CoachSession) -> bool:
    """Has this session got content the last fold didn't include?

    Python twin of the sweep's SQL filter in `fold_pending_sessions`."""
    watermark = session.memory_folded_msgs or 0
    if _message_count(session) > watermark:
        return True
    return bool(session.synthesis) and not session.memory_folded_synthesis


def _write_fold_state(db: Session, session: CoachSession, **values) -> None:
    """Write fold bookkeeping WITHOUT touching ``updated_at``.

    ``coach_sessions.updated_at`` is ``onupdate=now()`` and means "last user
    activity": the idle rule reads it, the session list sorts on it, and for a
    closed session it is shown as the close date. An ORM write would bump it,
    so an idle session would look freshly active after every fold. A Core
    UPDATE that sets ``updated_at`` to itself keeps it, and the in-memory
    object is synced without marking it dirty. Not committed here."""
    db.execute(
        update(CoachSession)
        .where(CoachSession.id == session.id)
        .values(updated_at=CoachSession.updated_at, **values)
    )
    for key, value in values.items():
        set_committed_value(session, key, value)


def _mark_folded(db: Session, session: CoachSession) -> None:
    _write_fold_state(
        db,
        session,
        memory_folded_msgs=_message_count(session),
        memory_folded_synthesis=bool(session.synthesis),
        memory_fold_failures=0,
    )


def record_fold_failure(db: Session, session_id: UUID) -> None:
    """Count one failed fold against a session. Rolls back the failed
    compaction first, then commits only the counter. Never raises: this is
    bookkeeping on an already-failed path."""
    try:
        db.rollback()
        db.execute(
            update(CoachSession)
            .where(CoachSession.id == session_id)
            .values(
                updated_at=CoachSession.updated_at,
                memory_fold_failures=CoachSession.memory_fold_failures + 1,
            )
        )
        db.commit()
    except Exception:
        log.warning("could not record fold failure for session %s", session_id, exc_info=True)
        db.rollback()


def _budget_for(context: str) -> int:
    return _CORE_BUDGET_CHARS if context == _CORE_CONTEXT else _CONTEXT_BUDGET_CHARS


def _load_entries(db: Session, account_id: UUID, context: str) -> list[CoachMemoryEntry]:
    """Entries for one layer, in the canonical render order.

    ``(created_at, id)`` is load-bearing rather than cosmetic: `_memory_block`
    ships these as a system block carrying ``cache_control: ephemeral``, so a
    non-deterministic order would reshuffle the block and bust the prompt cache
    on every coach turn. ``id`` breaks ties because two entries written by the
    same compaction share a transaction timestamp.
    """
    return list(
        db.execute(
            select(CoachMemoryEntry)
            .where(
                CoachMemoryEntry.account_id == account_id,
                CoachMemoryEntry.context == context,
            )
            .order_by(CoachMemoryEntry.created_at, CoachMemoryEntry.id)
        ).scalars()
    )


def is_expired(entry: CoachMemoryEntry, today: date) -> bool:
    return entry.valid_until is not None and entry.valid_until < today


def _date_note(entry: CoachMemoryEntry) -> str:
    parts = []
    if entry.observed_at is not None:
        parts.append(f"as of {entry.observed_at.isoformat()}")
    if entry.valid_until is not None:
        parts.append(f"until {entry.valid_until.isoformat()}")
    return f" ({'; '.join(parts)})" if parts else ""


def _render_entries_for_prompt(entries: list[CoachMemoryEntry], today: date) -> str:
    """Entry list as ``<id> [PINNED] [EXPIRED] (as of …; until …): text``
    lines for the compactor (dates since migration 0225)."""
    if not entries:
        return "(none yet)"
    return "\n".join(
        f"{e.id}{' [PINNED]' if e.pinned else ''}"
        f"{' [EXPIRED]' if is_expired(e, today) else ''}{_date_note(e)}: {e.text}"
        for e in entries
    )


# Furthest ahead a compactor-set `valid_until` may sit. Anything later is a
# hallucinated or mis-parsed date, not a time-bound fact.
_MAX_VALID_UNTIL_DAYS = 5 * 366


def _parse_valid_until(raw: object, today: date) -> date | None:
    """The model's optional `valid_until`, or None when absent or unusable.
    Never a reason to reject the operation itself: the fact is still worth
    keeping without its end date."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        parsed = date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None
    if parsed > today + timedelta(days=_MAX_VALID_UNTIL_DAYS):
        return None
    return parsed


def _plan_operations(
    raw_ops: list,
    by_id: dict[str, CoachMemoryEntry],
    today: date | None = None,
) -> tuple[list[tuple], list[str]]:
    """Turn the model's operations into concrete actions, dropping invalid ones.

    Returns ``(plan, rejected)``. Every invariant the model must not be trusted
    with is enforced here:

    - an id must exist AND belong to this account's entries (``by_id`` only ever
      holds rows already scoped to the account);
    - a PINNED entry can be neither replaced nor removed — it is the user's, and
      the deferred memory-UX layer is what will let them change it;
    - unknown ops, unknown layers, empty text and hallucinated ids are skipped
      INDIVIDUALLY rather than aborting the batch, because one bad id in an
      otherwise good set should not cost the user the whole compaction.
    """
    plan: list[tuple] = []
    rejected: list[str] = []
    today = today or datetime.now(UTC).date()

    for raw in raw_ops if isinstance(raw_ops, list) else []:
        if not isinstance(raw, dict):
            rejected.append("non-object operation")
            continue
        op = (raw.get("op") or "").strip().lower()
        if op not in _VALID_OPS:
            rejected.append(f"unknown op {op!r}")
            continue

        if op == "add":
            layer = (raw.get("layer") or "").strip().lower()
            text = (raw.get("text") or "").strip()
            if layer not in _VALID_LAYERS:
                rejected.append(f"add with unknown layer {layer!r}")
                continue
            if not text:
                rejected.append("add with empty text")
                continue
            plan.append(("add", layer, text, _parse_valid_until(raw.get("valid_until"), today)))
            continue

        entry = by_id.get(str(raw.get("id") or "").strip())
        if entry is None:
            # Hallucinated or already-removed id. Common enough to expect.
            rejected.append(f"{op} on unknown id {raw.get('id')!r}")
            continue
        if entry.pinned:
            rejected.append(f"{op} on PINNED entry {entry.id}")
            continue

        if op == "remove":
            plan.append(("remove", entry, None))
        else:
            text = (raw.get("text") or "").strip()
            if not text:
                rejected.append("replace with empty text")
                continue
            plan.append(
                ("replace", entry, text, _parse_valid_until(raw.get("valid_until"), today))
            )

    return plan, rejected


def _project_sizes(
    current: dict[str, list[CoachMemoryEntry]],
    plan: list[tuple],
    context: str,
) -> dict[str, int]:
    """Total characters per layer if ``plan`` were applied. Pure — no writes.

    Budget is checked BEFORE persisting, so an over-budget result costs a retry
    rather than a bad row.
    """
    sizes = {
        layer: sum(len(e.text) for e in entries) for layer, entries in current.items()
    }
    for action in plan:
        kind = action[0]
        if kind == "add":
            layer, text = action[1], action[2]
            target = _CORE_CONTEXT if layer == "core" else context
            sizes[target] = sizes.get(target, 0) + len(text)
        elif kind == "remove":
            entry = action[1]
            sizes[entry.context] = sizes.get(entry.context, 0) - len(entry.text)
        else:
            entry, text = action[1], action[2]
            sizes[entry.context] = sizes.get(entry.context, 0) - len(entry.text) + len(text)
    return sizes


def _over_budget(sizes: dict[str, int]) -> dict[str, int]:
    """Layers exceeding their budget, mapped to the overage in characters."""
    over = {}
    for layer, size in sizes.items():
        budget = _budget_for(layer)
        if size > budget:
            over[layer] = size - budget
    return over


def edit_fits_budget(
    entries: list[CoachMemoryEntry],
    context: str,
    *,
    replace_id: UUID | str | None = None,
    new_text: str | None = None,
    add_text: str | None = None,
) -> bool:
    """Would a user edit keep this layer inside its budget? Pure — no writes.

    The memory UX (plan Step 2, 2026-09-06) lets the user edit, add and forget
    entries. The compactor GUARANTEES the per-layer budget and refuses to
    store an over-budget result; a user edit must never push a layer over,
    or the next compaction would refuse and memory would stop compounding.
    ``entries`` are this layer's rows; ``replace_id`` + ``new_text`` model an
    edit, ``add_text`` a new pinned entry. Forgetting always fits.
    """
    size = sum(len(e.text) for e in entries)
    if replace_id is not None and new_text is not None:
        wanted = str(replace_id)
        for e in entries:
            if str(e.id) == wanted:
                size += len(new_text) - len(e.text)
                break
    if add_text is not None:
        size += len(add_text)
    return size <= _budget_for(context)


def compact_coach_memory(
    db: Session,
    account_id: UUID,
    context: str,
    closed_session: CoachSession,
    *,
    today: date | None = None,
    wrapup: dict | None = None,
) -> CoachMemory | None:
    """Fold a freshly-closed coach session into the entry-based memory for
    (account_id, context), plus the cross-context ``_core`` layer.

    Returns the container ``CoachMemory`` row, or None when the compaction was a
    no-op (already folded, or the session had nothing usable).

    Also called for idle open sessions by `fold_pending_sessions`, and for a
    session resumed after an earlier fold, in which case only the turns after
    the watermark are sent.

    Raises ``LLMError`` on compactor failure, and ``CompactionRefused`` (an
    ``LLMError``) when still over budget after the retry; callers wrap in
    try/except so the close path stays robust, and count the failure with
    `record_fold_failure` so the daily sweep retries it.

    A truncated response fails HERE, at the JSON parse, rather than degrading
    into a corrupted digest — that is the structural point of the operations
    contract.

    ``wrapup`` (a caller-owned dict, migration 0229): when given, the call uses
    the ``coach_session_wrapup`` kind, which also returns the closing
    commitment. The first parsed answer is stored in ``wrapup["parsed"]``
    before the budget check, so the commitment survives a refused compaction.
    The key is absent when no answer was parsed (no-op, LLM error,
    truncation); the caller then falls back to the separate commitment call.
    """
    if str(closed_session.account_id) != str(account_id):
        # Defensive — caller is api/coach.py which already ownership-checks, but
        # the agent shouldn't trust that.
        log.warning(
            "compact_coach_memory: session %s does not belong to account %s",
            closed_session.id, account_id,
        )
        return None

    if context == _CORE_CONTEXT:
        # The sentinel layer is written as a side effect of compacting a real
        # context — it is never a compaction target itself.
        log.warning("compact_coach_memory: refusing sentinel context %r", context)
        return None

    row = db.execute(
        select(CoachMemory).where(
            CoachMemory.account_id == account_id,
            CoachMemory.context == context,
        )
    ).scalar_one_or_none()

    session_id_str = str(closed_session.id)
    already_listed = row is not None and session_id_str in (row.entry_source_session_ids or [])
    if closed_session.memory_folded_msgs is None and already_listed:
        # Folded by an instance that predates the 0224 watermark (deploy
        # window). Adopt it as folded rather than fold it a second time.
        _mark_folded(db, closed_session)
        db.commit()
        return None
    # Idempotency is the per-session watermark since 0224: fold only when the
    # session has turns (or a synthesis) the last fold didn't include. A
    # session resumed after an idle fold is refolded from its watermark.
    if not fold_is_due(closed_session):
        return None
    watermark = closed_session.memory_folded_msgs or 0

    new_content = _serialise_session_for_compact(closed_session, from_message=watermark)
    if not new_content.strip():
        # No user turns, no synthesis, no focus_notes — nothing to fold. Don't
        # burn an LLM call, and don't let the sweep pick it up again.
        _mark_folded(db, closed_session)
        db.commit()
        return None

    core_entries = _load_entries(db, account_id, _CORE_CONTEXT)
    context_entries = _load_entries(db, account_id, context)
    by_id = {str(e.id): e for e in (*core_entries, *context_entries)}

    prompt_kind = _WRAPUP_PROMPT_KIND if wrapup is not None else _OPS_PROMPT_KIND
    max_tokens = _WRAPUP_MAX_TOKENS if wrapup is not None else _COMPACT_MAX_TOKENS
    prompt = get_prompt(db, prompt_kind)
    system_blocks = [{"type": "text", "text": prompt}]
    today = today or datetime.now(UTC).date()
    # The session's last activity, not today: a backlog fold of an idle session
    # must date its facts to when the candidate said them.
    session_date = (
        closed_session.updated_at.date() if closed_session.updated_at else today
    )

    def _user_message(extra: str = "") -> str:
        # Session content and stored entries are BOTH user-derived, so both go
        # inside the data envelope. Migration 0054 established this anchor for
        # nine agent kinds; the compactor predates none of them by accident —
        # it was created in 0067, after 0054, and simply never got it. It
        # matters more now: v3 can write directly into `_core`, which is
        # injected into every future coach turn in every context.
        # Dates are system-provided, so they sit OUTSIDE the data envelope.
        return (
            f"TODAY: {today.isoformat()}\n"
            f"SESSION DATE: {session_date.isoformat()}\n\n"
            "CURRENT CORE ENTRIES:\n"
            + _wrap_user_data("core_entries", _render_entries_for_prompt(core_entries, today))
            + "\n\nCURRENT CONTEXT ENTRIES:\n"
            + _wrap_user_data(
                "context_entries", _render_entries_for_prompt(context_entries, today)
            )
            + "\n\nNEWLY CLOSED SESSION:\n"
            + _wrap_user_data("closed_session", new_content)
            + extra
        )

    def _ask(extra: str = "") -> tuple[list, dict]:
        meta: dict = {}
        kwargs = {
            "system_blocks": system_blocks,
            "messages": [{"role": "user", "content": _user_message(extra)}],
            "max_tokens": max_tokens,
            "prompt_kind": prompt_kind,
            "meta": meta,
        }
        # Literal agent names: Admin -> Prompts reads usage stats by them.
        if wrapup is not None:
            raw = call("coach_session_wrapup", db, account_id, **kwargs)
        else:
            raw = call("coach_memory_compact", db, account_id, **kwargs)
        if meta.get("truncated"):
            # Backstop from Phase 1. The operations contract makes this far less
            # likely — a cut response usually fails to parse first — but a cut
            # that happens to land on a syntactically valid prefix would
            # otherwise silently drop the operations after it.
            raise LLMError(
                f"compactor response truncated (out_tokens={meta.get('out_tokens')})"
            )
        parsed = _extract_json(raw)
        if wrapup is not None and "parsed" not in wrapup:
            # First answer only: the budget retry is about operations.
            wrapup["parsed"] = parsed
        return parsed.get("operations", []), meta

    raw_ops, _ = _ask()
    plan, rejected = _plan_operations(raw_ops, by_id, today)
    if rejected:
        log.warning(
            "compactor: %d operation(s) rejected for account %s context %r: %s",
            len(rejected), account_id, context, "; ".join(rejected[:5]),
        )

    current = {_CORE_CONTEXT: core_entries, context: context_entries}
    over = _over_budget(_project_sizes(current, plan, context))

    if over:
        # Hermes's overflow rule, collapsed to one deterministic round because
        # we have no tool loop: tell the model exactly how far over it is and
        # let it consolidate. Asking is cheap; guessing what to evict is not
        # ours to do.
        detail = ", ".join(f"{layer} by {n} characters" for layer, n in over.items())
        log.info("compactor over budget (%s) for account %s — retrying once", detail, account_id)
        retry_ops, _ = _ask(
            f"\n\nYour previous operations left the memory OVER BUDGET: {detail}. "
            "Return a revised, complete operations list that fits. Merge related "
            "entries with `replace` and `remove` the leftovers. Do not drop "
            "anything important, and do not touch PINNED entries."
            + (" Keep the same JSON shape." if wrapup is not None else "")
        )
        plan, rejected = _plan_operations(retry_ops, by_id, today)
        over = _over_budget(_project_sizes(current, plan, context))
        if over:
            # Refuse rather than store something over budget or silently evict
            # on the model's behalf.
            detail = ", ".join(f"{k} by {v}" for k, v in over.items())
            log.warning(
                "compactor still over budget after retry (%s) for account %s context %r — "
                "keeping prior memory",
                detail, account_id, context,
            )
            # Prior memory is untouched and the watermark not advanced, so the
            # daily sweep retries this session (bounded by MAX_FOLD_FAILURES).
            raise CompactionRefused(f"still over budget after retry: {detail}")

    if not plan:
        # A session that changes nothing is a legitimate outcome the prompt
        # explicitly allows. Still mark it folded — re-running would produce the
        # same empty plan and burn another call.
        log.info("compactor: no-op for account %s context %r", account_id, context)

    now_sources = [session_id_str]
    for action in plan:
        kind = action[0]
        if kind == "add":
            _, layer, text, valid_until = action
            db.add(
                CoachMemoryEntry(
                    id=uuid4(),
                    account_id=account_id,
                    context=_CORE_CONTEXT if layer == "core" else context,
                    text=text,
                    pinned=False,
                    source_session_ids=list(now_sources),
                    observed_at=session_date,
                    valid_until=valid_until,
                )
            )
        elif kind == "remove":
            db.delete(action[1])
        else:
            _, entry, text, valid_until = action
            entry.text = text
            entry.observed_at = session_date
            entry.valid_until = valid_until
            sources = list(entry.source_session_ids or [])
            if session_id_str not in sources:
                sources.append(session_id_str)
            entry.source_session_ids = sources

    if row is None:
        row = CoachMemory(
            id=uuid4(),
            account_id=account_id,
            context=context,
            digest_md="",
            source_session_ids=[],
            entry_source_session_ids=[session_id_str],
            token_estimate=0,
        )
        db.add(row)
    elif not already_listed:
        folded = list(row.entry_source_session_ids or [])
        folded.append(session_id_str)
        row.entry_source_session_ids = folded
    _mark_folded(db, closed_session)

    # Rough token estimate over the context layer, for ops visibility. The
    # billed figure is in llm_usage; this is the cheap surface.
    projected = _project_sizes(current, plan, context)
    row.token_estimate = max(0, projected.get(context, 0)) // 4

    # One transaction, unlike the v2 two-commit dance. The old code committed the
    # per-context digest separately because the core upsert could lose an
    # IntegrityError race on the unique (account_id, context) index. Entries have
    # no unique constraint to race on — inserts are independent rows — so both
    # layers and the idempotency bump commit together, and a failure rolls back
    # cleanly instead of leaving the two layers disagreeing.
    db.commit()
    db.refresh(row)
    return row


def fold_pending_sessions(
    db: Session,
    *,
    now: datetime | None = None,
    limit: int = FOLD_SWEEP_LIMIT,
    account_id: UUID | None = None,
) -> dict[str, int]:
    """Daily sweep: fold every session that is closed or idle for
    ``FOLD_IDLE_HOURS`` and has turns its last fold didn't include.

    Covers the three ways memory used to be lost: a session never closed, a fold
    that errored, and a fold refused as over budget. Oldest first, so when a
    user has a backlog the newest session is folded last and wins any conflict.

    Only accounts with coach consent (Art. 9: folding sends the transcript to
    the model, exactly as the close path does). Sessions of withdrawn accounts
    are left untouched. Run from `app.cron.run_maintenance`; returns counts for
    its log line. ``account_id`` scopes the sweep to one account (tests).
    """
    now = now or datetime.now(UTC)
    idle_before = now - timedelta(hours=FOLD_IDLE_HOURS)
    msg_count = func.jsonb_array_length(CoachSession.messages)

    stmt = (
        select(CoachSession)
        .join(Account, Account.id == CoachSession.account_id)
        .where(
            Account.coach_consent_at.is_not(None),
            CoachSession.context != _CORE_CONTEXT,
            CoachSession.memory_fold_failures < MAX_FOLD_FAILURES,
            or_(CoachSession.status == "closed", CoachSession.updated_at < idle_before),
            or_(
                msg_count > func.coalesce(CoachSession.memory_folded_msgs, 0),
                # jsonb_typeof, not IS NOT NULL: a synthesis explicitly set to
                # None is stored as JSON null, which is not a synthesis.
                (func.jsonb_typeof(CoachSession.synthesis) == "object")
                & (CoachSession.memory_folded_synthesis.is_(False)),
            ),
        )
        .order_by(CoachSession.updated_at, CoachSession.id)
        .limit(limit)
    )
    if account_id is not None:
        stmt = stmt.where(CoachSession.account_id == account_id)
    sessions = list(db.execute(stmt).scalars())

    counts = {"due": len(sessions), "folded": 0, "failed": 0, "skipped_budget": 0}
    for session in sessions:
        session_id = session.id
        try:
            compact_coach_memory(db, session.account_id, session.context, session)
            counts["folded"] += 1
        except BudgetExceeded:
            # The account's daily LLM budget is spent. Not the session's fault:
            # leave it due for tomorrow without burning a retry.
            db.rollback()
            counts["skipped_budget"] += 1
        except Exception:
            log.warning("fold sweep: compaction failed for session %s", session_id, exc_info=True)
            record_fold_failure(db, session_id)
            counts["failed"] += 1
    return counts
