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

from app.agents import LLMError, call, get_prompt
from app.models.coach_memory import CoachMemory
from app.models.coach_session import CoachSession

log = logging.getLogger(__name__)

# Sentinel context for the cross-context core-facts digest (C-P1-9,
# Batch 8). Lives in the same coach_memory table — the unique
# (account_id, context) index supports it as-is, and `_ALLOWED_CONTEXTS`
# in api/coach.py doesn't include it, so no session can ever be created
# in this context.
_CORE_CONTEXT = "_core"

# Literal sentinel lines splitting the compactor's v2 two-part output
# (migration 0162). Literal lines rather than markdown headings because
# the digest body already uses headings — same philosophy as the
# `<<stage:LABEL>>` sentinel.
_CORE_SENTINEL = "===CORE==="
_CONTEXT_SENTINEL = "===CONTEXT==="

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


def _split_core_context(text: str) -> tuple[str | None, str]:
    """Split the compactor's v2 two-part output into (core, context)
    digests. Degrades gracefully: when the sentinels are missing or
    garbled (wrong order), returns (None, cleaned_text) — the
    per-context digest still updates from the whole output (v1
    behaviour) and the core row is left untouched. Never raises."""
    core_i = text.find(_CORE_SENTINEL)
    ctx_i = text.find(_CONTEXT_SENTINEL)
    if core_i == -1 or ctx_i == -1 or ctx_i < core_i:
        cleaned = "\n".join(
            line
            for line in text.splitlines()
            if line.strip() not in (_CORE_SENTINEL, _CONTEXT_SENTINEL)
        )
        return None, cleaned.strip()
    core = text[core_i + len(_CORE_SENTINEL) : ctx_i].strip()
    context_digest = text[ctx_i + len(_CONTEXT_SENTINEL) :].strip()
    return (core or None), context_digest


def compact_coach_memory(
    db: Session,
    account_id: UUID,
    context: str,
    closed_session: CoachSession,
) -> CoachMemory | None:
    """Fold a freshly-closed coach session into the rolling digest for
    (account_id, context). Returns the updated CoachMemory row, or
    None if the compaction was a no-op (session already folded in or
    session had no usable content).

    Idempotent — re-running with the same closed_session.id is a
    no-op. The row is upserted on first compaction.

    Raises `LLMError` on compactor failure; callers wrap in try/except
    so the close path stays robust.
    """
    if str(closed_session.account_id) != str(account_id):
        # Defensive — caller is api/coach.py which already ownership-
        # checks, but the agent shouldn't trust that.
        log.warning(
            "compact_coach_memory: session %s does not belong to account %s",
            closed_session.id, account_id,
        )
        return None

    if context == _CORE_CONTEXT:
        # The sentinel context is written as a side effect of compacting
        # a real context — it is never a compaction target itself.
        log.warning("compact_coach_memory: refusing sentinel context %r", context)
        return None

    row = db.execute(
        select(CoachMemory).where(
            CoachMemory.account_id == account_id,
            CoachMemory.context == context,
        )
    ).scalar_one_or_none()
    core_row = db.execute(
        select(CoachMemory).where(
            CoachMemory.account_id == account_id,
            CoachMemory.context == _CORE_CONTEXT,
        )
    ).scalar_one_or_none()

    # Idempotency: if this session is already folded in, skip. The
    # source_session_ids list holds string UUIDs (JSONB doesn't
    # preserve Python uuid types).
    session_id_str = str(closed_session.id)
    if row is not None and session_id_str in (row.source_session_ids or []):
        return None

    new_content = _serialise_session_for_compact(closed_session)
    if not new_content.strip():
        # Session had no user turns + no synthesis + no focus_notes —
        # nothing to fold. Don't burn an LLM call.
        return None

    prior_digest = (row.digest_md if row else "") or (
        "(no prior digest — this is the first compaction)"
    )
    prior_core = (core_row.digest_md if core_row else "") or (
        "(no prior core digest — this is the first compaction)"
    )
    prompt = get_prompt(db, "coach_memory_compact")

    # User message holds the data; the prompt template is the system
    # block. Same shape as the other DB-stored prompts in this codebase
    # (cf. extractor, synthesis).
    user_message = (
        "PRIOR CORE DIGEST:\n"
        f"{prior_core}\n\n"
        "PRIOR DIGEST:\n"
        f"{prior_digest}\n\n"
        "NEW SESSION (just closed):\n"
        f"{new_content}"
    )
    system_blocks = [{"type": "text", "text": prompt}]
    messages = [{"role": "user", "content": user_message}]

    # `meta` is populated in place by `call()` just before it returns —
    # stop_reason / truncated / out_tokens. Without it we cannot tell a
    # complete response from a cut one, which is the whole bug below.
    meta: dict = {}
    try:
        raw_output = call(
            "coach_memory_compact",
            db,
            account_id,
            system_blocks=system_blocks,
            messages=messages,
            max_tokens=_COMPACT_MAX_TOKENS,
            prompt_kind="coach_memory_compact",
            meta=meta,
        )
    except LLMError:
        # Bubble up — caller decides whether to swallow (close path
        # does; ad-hoc admin calls might want to surface the error).
        raise

    if meta.get("truncated"):
        # A truncated response is WORSE than no response, and silently so.
        # The prompt emits `===CORE===` then `===CONTEXT===`, and max_tokens
        # cuts the tail — so a cut response loses the `===CONTEXT===` marker
        # entirely. `_split_core_context` then takes its v1-compatibility
        # branch, cannot tell a truncated v2 output from a legitimate v1 one,
        # and returns (None, <the CORE text>) — which the code below would
        # write into the per-CONTEXT digest, mid-sentence, leaving the core
        # row stale. That digest is injected into every subsequent coach turn
        # AND fed back as `prior_digest` next compaction, so the damage
        # compounds.
        #
        # Refuse. Leaving both rows untouched is this module's existing
        # degradation contract (see the empty-response and empty-context
        # branches below) and, critically, we do NOT append to
        # source_session_ids — so the next close retries this session rather
        # than skipping it as already-folded.
        log.warning(
            "coach memory compaction truncated (out_tokens=%s max_tokens=%s) — "
            "keeping prior digests for account %s context %r",
            meta.get("out_tokens"), meta.get("max_tokens"), account_id, context,
        )
        return row

    if not raw_output or not raw_output.strip():
        # Empty response — treat as "leave prior digest intact" per
        # the prompt contract. Don't overwrite with empty content.
        return row

    core_digest, updated_digest = _split_core_context(raw_output)
    if not updated_digest:
        # No usable per-context part — leave both rows intact rather
        # than overwriting the context digest with empty content.
        return row

    sources = list(row.source_session_ids or []) if row else []
    sources.append(session_id_str)
    # Rough token estimate: ~4 chars per token. The model output's
    # exact billed tokens are recorded in usage_logs by `call()`; this
    # is a cheap surface for ops + admin without re-querying that.
    token_est = len(updated_digest) // 4

    if row is None:
        row = CoachMemory(
            id=uuid4(),
            account_id=account_id,
            context=context,
            digest_md=updated_digest,
            source_session_ids=sources,
            token_estimate=token_est,
        )
        db.add(row)
    else:
        row.digest_md = updated_digest
        row.source_session_ids = sources
        row.token_estimate = token_est

    # Commit the per-context digest FIRST, in its own transaction. The
    # core upsert below can lose a race (IntegrityError on the unique
    # index when two contexts close near-simultaneously) — sharing one
    # commit would roll the per-context digest back with it (2026-06-11
    # Batch 8 review finding). Committing here means the race loses
    # only the core update, which is the trade-off the ADR accepts.
    db.commit()
    db.refresh(row)

    if core_digest is not None:
        # Upsert the cross-context core row (C-P1-9). Its own
        # source_session_ids idempotency list — sessions from EVERY
        # context fold into this one row. Own try/except + commit so
        # a lost race degrades to "core update skipped this close";
        # the next close in any context rebuilds it.
        try:
            if core_row is None:
                core_row = CoachMemory(
                    id=uuid4(),
                    account_id=account_id,
                    context=_CORE_CONTEXT,
                    digest_md=core_digest,
                    source_session_ids=[session_id_str],
                    token_estimate=len(core_digest) // 4,
                )
                db.add(core_row)
            else:
                core_sources = list(core_row.source_session_ids or [])
                if session_id_str not in core_sources:
                    core_sources.append(session_id_str)
                core_row.digest_md = core_digest
                core_row.source_session_ids = core_sources
                core_row.token_estimate = len(core_digest) // 4
            db.commit()
        except Exception:
            log.exception(
                "core memory upsert failed for account %s (context %s)",
                account_id, context,
            )
            db.rollback()
    return row
