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
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import LLMError, _extract_json, _wrap_user_data, call, get_prompt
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


def _serialise_session_for_compact(session: CoachSession) -> str:
    """Render the closed session as compact context for the
    compactor: focus_notes + last N user turns (trimmed) + synthesis
    JSON if present. We deliberately exclude assistant turns — they
    are LLM-generated paraphrase, and re-folding them into a memory
    digest amplifies drift. The candidate's own words are the signal.
    """
    parts: list[str] = []
    focus = (session.focus_notes or "").strip()
    if focus:
        parts.append(f"focus_notes: {focus[:500]}")

    user_turns: list[str] = []
    for m in session.messages or []:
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

# Seeded by 0193 under a NEW kind. `coach_memory_compact` (the sentinel-based v2
# body) is deliberately left live and unread by this code — during a Render
# rollout the migration commits while old instances still serve, and they must
# keep getting the prompt shape they were built for. See 0193's docstring.
_OPS_PROMPT_KIND = "coach_memory_compact_ops"

_VALID_OPS = {"add", "replace", "remove"}
_VALID_LAYERS = {"core", "context"}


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


def _render_entries_for_prompt(entries: list[CoachMemoryEntry]) -> str:
    """Entry list as ``<id> [PINNED] text`` lines for the compactor."""
    if not entries:
        return "(none yet)"
    return "\n".join(
        f"{e.id}{' [PINNED]' if e.pinned else ''}: {e.text}" for e in entries
    )


def _plan_operations(
    raw_ops: list,
    by_id: dict[str, CoachMemoryEntry],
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
            plan.append(("add", layer, text))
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
            plan.append(("replace", entry, text))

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
            _, layer, text = action
            target = _CORE_CONTEXT if layer == "core" else context
            sizes[target] = sizes.get(target, 0) + len(text)
        elif kind == "remove":
            _, entry, _ = action
            sizes[entry.context] = sizes.get(entry.context, 0) - len(entry.text)
        else:
            _, entry, text = action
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
) -> CoachMemory | None:
    """Fold a freshly-closed coach session into the entry-based memory for
    (account_id, context), plus the cross-context ``_core`` layer.

    Returns the container ``CoachMemory`` row, or None when the compaction was a
    no-op (already folded, or the session had nothing usable).

    Raises ``LLMError`` on compactor failure; callers wrap in try/except so the
    close path stays robust. Note that a truncated response now fails HERE, at
    the JSON parse, rather than degrading into a corrupted digest — that is the
    structural point of the operations contract.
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
    # Idempotency gates on the ENTRIES-era list, not `source_session_ids`. A
    # session folded by an old instance during the 0193 rollout appends only to
    # the legacy list, so it must still be foldable here. See 0193's docstring.
    if row is not None and session_id_str in (row.entry_source_session_ids or []):
        return None

    new_content = _serialise_session_for_compact(closed_session)
    if not new_content.strip():
        # No user turns, no synthesis, no focus_notes — nothing to fold. Don't
        # burn an LLM call.
        return None

    core_entries = _load_entries(db, account_id, _CORE_CONTEXT)
    context_entries = _load_entries(db, account_id, context)
    by_id = {str(e.id): e for e in (*core_entries, *context_entries)}

    prompt = get_prompt(db, _OPS_PROMPT_KIND)
    system_blocks = [{"type": "text", "text": prompt}]

    def _user_message(extra: str = "") -> str:
        # Session content and stored entries are BOTH user-derived, so both go
        # inside the data envelope. Migration 0054 established this anchor for
        # nine agent kinds; the compactor predates none of them by accident —
        # it was created in 0067, after 0054, and simply never got it. It
        # matters more now: v3 can write directly into `_core`, which is
        # injected into every future coach turn in every context.
        return (
            "CURRENT CORE ENTRIES:\n"
            + _wrap_user_data("core_entries", _render_entries_for_prompt(core_entries))
            + "\n\nCURRENT CONTEXT ENTRIES:\n"
            + _wrap_user_data("context_entries", _render_entries_for_prompt(context_entries))
            + "\n\nNEWLY CLOSED SESSION:\n"
            + _wrap_user_data("closed_session", new_content)
            + extra
        )

    def _ask(extra: str = "") -> tuple[list, dict]:
        meta: dict = {}
        raw = call(
            "coach_memory_compact",
            db,
            account_id,
            system_blocks=system_blocks,
            messages=[{"role": "user", "content": _user_message(extra)}],
            max_tokens=_COMPACT_MAX_TOKENS,
            prompt_kind=_OPS_PROMPT_KIND,
            meta=meta,
        )
        if meta.get("truncated"):
            # Backstop from Phase 1. The operations contract makes this far less
            # likely — a cut response usually fails to parse first — but a cut
            # that happens to land on a syntactically valid prefix would
            # otherwise silently drop the operations after it.
            raise LLMError(
                f"compactor response truncated (out_tokens={meta.get('out_tokens')})"
            )
        parsed = _extract_json(raw)
        return parsed.get("operations", []), meta

    raw_ops, _ = _ask()
    plan, rejected = _plan_operations(raw_ops, by_id)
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
        )
        plan, rejected = _plan_operations(retry_ops, by_id)
        over = _over_budget(_project_sizes(current, plan, context))
        if over:
            # Refuse rather than store something over budget or silently evict
            # on the model's behalf. Prior memory is untouched and the session
            # stays unfolded, so the next close retries it.
            log.warning(
                "compactor still over budget after retry (%s) for account %s context %r — "
                "keeping prior memory",
                ", ".join(f"{k} by {v}" for k, v in over.items()), account_id, context,
            )
            return row

    if not plan:
        # A session that changes nothing is a legitimate outcome the prompt
        # explicitly allows. Still mark it folded — re-running would produce the
        # same empty plan and burn another call.
        log.info("compactor: no-op for account %s context %r", account_id, context)

    now_sources = [session_id_str]
    for action in plan:
        kind = action[0]
        if kind == "add":
            _, layer, text = action
            db.add(
                CoachMemoryEntry(
                    id=uuid4(),
                    account_id=account_id,
                    context=_CORE_CONTEXT if layer == "core" else context,
                    text=text,
                    pinned=False,
                    source_session_ids=list(now_sources),
                )
            )
        elif kind == "remove":
            db.delete(action[1])
        else:
            _, entry, text = action
            entry.text = text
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
    else:
        folded = list(row.entry_source_session_ids or [])
        folded.append(session_id_str)
        row.entry_source_session_ids = folded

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
