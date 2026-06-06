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

# Cap on user-turn content fed to the compactor. Tail of the session
# (most recent 20 turns) is the value-dense end; pre-cap full
# transcripts can push the prompt past Haiku's cost-effective range.
_MAX_USER_TURNS = 20
# Per-turn character cap so a single long paste doesn't dominate the
# prompt. ~1.5k chars ≈ ~400 tokens — enough for a paragraph, not for
# a whole CV.
_MAX_TURN_CHARS = 1500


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

    row = db.execute(
        select(CoachMemory).where(
            CoachMemory.account_id == account_id,
            CoachMemory.context == context,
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
    prompt = get_prompt(db, "coach_memory_compact")

    # User message holds the data; the prompt template is the system
    # block. Same shape as the other DB-stored prompts in this codebase
    # (cf. extractor, synthesis).
    user_message = (
        "PRIOR DIGEST:\n"
        f"{prior_digest}\n\n"
        "NEW SESSION (just closed):\n"
        f"{new_content}"
    )
    system_blocks = [{"type": "text", "text": prompt}]
    messages = [{"role": "user", "content": user_message}]

    try:
        updated_digest = call(
            "coach_memory_compact",
            db,
            account_id,
            system_blocks=system_blocks,
            messages=messages,
            max_tokens=1200,
            prompt_kind="coach_memory_compact",
        )
    except LLMError:
        # Bubble up — caller decides whether to swallow (close path
        # does; ad-hoc admin calls might want to surface the error).
        raise

    if not updated_digest or not updated_digest.strip():
        # Empty response — treat as "leave prior digest intact" per
        # the prompt contract. Don't overwrite with empty content.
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
            digest_md=updated_digest.strip(),
            source_session_ids=sources,
            token_estimate=token_est,
        )
        db.add(row)
    else:
        row.digest_md = updated_digest.strip()
        row.source_session_ids = sources
        row.token_estimate = token_est
    db.commit()
    db.refresh(row)
    return row
