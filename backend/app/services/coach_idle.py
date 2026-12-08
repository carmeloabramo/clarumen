"""Close coach sessions nobody has touched for a week (owner decision 2026-12-07).

Every coach surface resumes the newest *open* session for its context
(`GET /coach/sessions/current`), and a session only closes when the person
presses "Start fresh" or closes it on the Coach page. Closing a drawer does
not close the session, so a side panel could reopen a months-old thread.

This nightly step closes open sessions idle for ``IDLE_DAYS``. It is a plain
status change with no LLM call: the memory fold sweep (``coach_memory.
fold_pending_sessions``) already folds idle and closed sessions into coach
memory, so nothing said in them is lost. ``updated_at`` is kept as it was, so
the session list still sorts by real last activity rather than by tonight.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.coach_session import CoachSession

IDLE_DAYS = 7
# The coach surfaces (`api/coach.py::_ALLOWED_CONTEXTS`).
CONTEXTS = ("coach", "career_base", "offer_decision", "promotion", "negotiation", "role_fit")


def close_idle_sessions(db: Session, *, now: datetime | None = None) -> int:
    """Close open sessions with no activity for ``IDLE_DAYS``. Returns the count."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=IDLE_DAYS)
    result = db.execute(
        update(CoachSession)
        .where(
            CoachSession.status == "open",
            CoachSession.context.in_(CONTEXTS),
            CoachSession.updated_at < cutoff,
        )
        # Explicit value overrides the column's onupdate=now().
        .values(status="closed", updated_at=CoachSession.updated_at)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return int(result.rowcount or 0)
