"""Coach session wrap-up: memory and the closing commitment in one call.

Both explicit close paths (`POST /coach/sessions/{id}/close` and
`/save-to-library`) used to run two Haiku calls over the same serialised
session: the memory compactor (`coach_memory_compact_ops`) and commitment
capture (`coach_commitment_extract`). Migration 0229 seeds
`coach_session_wrapup`, which returns both:

    {"operations": [...], "commitment": {...} | null}

The combined call is used only when it can see the whole session: a session
the idle sweep already folded (watermark > 0) would send only the turns since
the fold, which is fine for memory but can miss a commitment stated earlier.
Then, and whenever the combined call yields no usable answer, the separate
`capture_commitment` call runs exactly as before. So the worst case is the old
behaviour, never a lost commitment.

Failure contract unchanged: nothing here may block the close. Memory and
commitment still fail independently — a refused or failed compaction does not
drop a commitment the model already returned, and a bad commitment does not
roll back memory (they commit in separate transactions).

`settings.coach_wrapup_combined` (env `COACH_WRAPUP_COMBINED`) switches back
to the two separate calls.
"""
from __future__ import annotations

import logging
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents.coach_commitment import (
    _validate_commitment_json,
    capture_commitment,
    commitment_captured,
    persist_commitment,
)
from app.agents.coach_memory import compact_coach_memory, record_fold_failure
from app.config import settings
from app.models.coach_session import CoachSession

log = logging.getLogger(__name__)


def _use_combined(db: Session, session: CoachSession) -> bool:
    if not settings.coach_wrapup_combined:
        return False
    if session.memory_folded_msgs:
        # Partly folded already: the fold would see only the tail.
        return False
    return not commitment_captured(db, session.id)


def wrap_up_session(
    db: Session,
    account_id: UUID,
    context: str,
    session: CoachSession,
) -> None:
    """Fold the closed session into memory and capture its commitment.
    Never raises."""
    session_id = session.id
    wrapup: dict | None = {} if _use_combined(db, session) else None

    try:
        compact_coach_memory(db, account_id, context, session, wrapup=wrapup)
    except Exception:
        log.exception("coach memory compaction failed for session %s", session_id)
        record_fold_failure(db, session_id)

    if wrapup is not None and "parsed" in wrapup:
        try:
            persist_commitment(
                db,
                account_id,
                context,
                session,
                _validate_commitment_json(wrapup["parsed"]),
            )
        except Exception:
            log.exception("commitment persist failed for session %s", session_id)
            db.rollback()
        return

    # Separate call: switch off, partly folded session, or the combined call
    # produced nothing usable (no-op, LLM error, truncated answer).
    try:
        capture_commitment(db, account_id, context, session)
    except Exception:
        log.exception("commitment capture failed for session %s", session_id)
