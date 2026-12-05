"""Commitment capture at coach session close (C-P1-10, Batch 8).

Extracts the candidate's closing commitment — the concrete next step
they said they would take — from a just-closed coach session, and
persists it to `coach_commitments`. The open commitment is injected
into the next session's system blocks (see
`agents.coach._commitment_block`) so the opening ritual can check on it.

Model: Haiku 4.5 — cheap structured extraction (CLAUDE.md cost
routing). Pinned via the prompt_templates.model column seeded in
migration 0161. Routes through `agents.call()` — session close runs in
a request context, so budget accounting applies (this is NOT one of the
four documented `call()` bypasses).

Capture is inline on session close, best-effort. Failures must NOT
block the close path: callers wrap this in try/except (see
`backend.app.api.coach.close_session`), in a try/except SEPARATE from
the memory compactor's so one failing never skips the other.
"""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import LLMError, call, get_prompt
from app.agents.coach_memory import _serialise_session_for_compact
from app.models.coach_commitment import CoachCommitment
from app.models.coach_session import CoachSession

log = logging.getLogger(__name__)

# Per-field character cap, mirroring the prompt contract ("at most 300
# characters"). Enforced again here because the model is untrusted.
_MAX_FIELD_CHARS = 300

_OPTIONAL_FIELDS = ("due", "obstacle", "accountability")


def _validate_commitment_json(value) -> dict | None:
    """Defensive validation of the extractor's output. Accepts the raw
    model string or an already-parsed object; returns a clean dict with
    keys next_step/due/obstacle/accountability, or None when the model
    reported no commitment OR the output is unusable. Never raises.
    """
    if isinstance(value, str):
        raw = value.strip().strip("`")
        if raw.startswith("json"):
            raw = raw[4:].strip()
        try:
            value = json.loads(raw)
        except (TypeError, ValueError):
            return None
    if not isinstance(value, dict):
        return None
    commitment = value.get("commitment")
    if not isinstance(commitment, dict):
        # {"commitment": null} is the contractual "no commitment made".
        return None
    next_step = commitment.get("next_step")
    if not isinstance(next_step, str) or not next_step.strip():
        return None
    cleaned: dict = {"next_step": next_step.strip()[:_MAX_FIELD_CHARS]}
    for key in _OPTIONAL_FIELDS:
        field = commitment.get(key)
        if isinstance(field, str) and field.strip():
            cleaned[key] = field.strip()[:_MAX_FIELD_CHARS]
        else:
            cleaned[key] = None
    return cleaned


def capture_commitment(
    db: Session,
    account_id: UUID,
    context: str,
    closed_session: CoachSession,
) -> CoachCommitment | None:
    """Extract and persist the closing commitment of `closed_session`.

    Returns the new open CoachCommitment row, or None when the session
    yielded no commitment (the candidate not being ready to commit is
    data, not an error) or capture was a no-op (double-close).

    Supersede-then-insert: any prior 'open' row for (account, context)
    flips to 'superseded' in the same transaction, keeping at most one
    open commitment per (account, context) at the application level.

    Raises `LLMError` on extraction failure; callers wrap in their own
    try/except so the close path stays robust.
    """
    if str(closed_session.account_id) != str(account_id):
        # Defensive — caller is api/coach.py which already ownership-
        # checks, but the agent shouldn't trust that.
        log.warning(
            "capture_commitment: session %s does not belong to account %s",
            closed_session.id, account_id,
        )
        return None

    # Idempotency vs double-close: `/close` can run twice on the same
    # session (`_get_session_owned_by` does not check status). One capture
    # per session, ever.
    if commitment_captured(db, closed_session.id):
        return None

    content = _serialise_session_for_compact(closed_session)
    if not content.strip():
        # No user turns, no synthesis, no focus_notes — nothing a
        # commitment could trace to. Don't burn an LLM call.
        return None

    prompt = get_prompt(db, "coach_commitment_extract")
    system_blocks = [{"type": "text", "text": prompt}]
    messages = [{"role": "user", "content": f"SESSION (just closed):\n{content}"}]

    try:
        raw = call(
            "coach_commitment_extract",
            db,
            account_id,
            system_blocks=system_blocks,
            messages=messages,
            max_tokens=500,
            prompt_kind="coach_commitment_extract",
        )
    except LLMError:
        # Bubble up — caller decides whether to swallow (close path does).
        raise

    return persist_commitment(
        db, account_id, context, closed_session, _validate_commitment_json(raw)
    )


def commitment_captured(db: Session, session_id: UUID) -> bool:
    """Has this session already produced a commitment row?"""
    return (
        db.execute(
            select(CoachCommitment.id).where(CoachCommitment.coach_session_id == session_id)
        ).first()
        is not None
    )


def persist_commitment(
    db: Session,
    account_id: UUID,
    context: str,
    closed_session: CoachSession,
    cleaned: dict | None,
) -> CoachCommitment | None:
    """Store an already-validated commitment (`_validate_commitment_json`
    output) for `closed_session`. Shared by `capture_commitment` and the
    combined wrap-up call (agents/coach_wrapup.py, migration 0229).

    No-op for None (no commitment made) and for a session that already has
    one (double-close). Supersede-then-insert, committed here.
    """
    if cleaned is None:
        return None
    if str(closed_session.account_id) != str(account_id):
        return None
    if commitment_captured(db, closed_session.id):
        return None

    now = datetime.now(UTC)
    open_rows = db.execute(
        select(CoachCommitment).where(
            CoachCommitment.account_id == account_id,
            CoachCommitment.context == context,
            CoachCommitment.status == "open",
        )
    ).scalars().all()
    for prior in open_rows:
        prior.status = "superseded"
        prior.resolved_at = now

    row = CoachCommitment(
        id=uuid4(),
        account_id=account_id,
        coach_session_id=closed_session.id,
        context=context,
        status="open",
        **cleaned,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row
