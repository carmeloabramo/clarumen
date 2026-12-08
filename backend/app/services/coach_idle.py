"""Close coach sessions nobody has touched for a week (owner decision 2026-12-07).

Every coach surface resumes the newest *open* session for its context
(`GET /coach/sessions/current`), and a session only closes when the person
presses "Start fresh" or closes it on the Coach page. Closing a drawer does
not close the session, so a side panel could reopen a months-old thread.

This nightly step closes open sessions idle for ``IDLE_DAYS``. ``updated_at``
is kept as it was, so the session list still sorts by real last activity.
Memory needs nothing here: the fold sweep (``coach_memory.
fold_pending_sessions``) already folds idle and closed sessions.

The closing commitment does (owner decision 2026-12-08). A manual close saves
"what I said I'd do next" (``coach_commitments``), which Home's Open loops and
the next session's opening check-in read. An abandoned session never got one,
so ``capture_idle_commitments`` runs the same capture for the sessions this
step just closed, with three guards:

- **recent only** (last activity within ``CAPTURE_MAX_IDLE_DAYS``): the first
  run closes a backlog of old sessions, and a months-old "I'll email the
  recruiter by Friday" must not appear on Home as an open loop;
- **newest in its context only**: capture supersedes the open commitment for
  (account, context), so an older session must never replace a newer one's;
- **coach consent only** (Art. 9: capture sends the transcript to the model,
  exactly as the close path does).

At most ``CAPTURE_LIMIT`` captures a night, each through ``agents.call()`` so
budget limits apply, each failure isolated.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.coach_session import CoachSession

log = logging.getLogger(__name__)

IDLE_DAYS = 7
CAPTURE_MAX_IDLE_DAYS = 14
CAPTURE_LIMIT = 100
# The coach surfaces (`api/coach.py::_ALLOWED_CONTEXTS`).
CONTEXTS = ("coach", "career_base", "offer_decision", "promotion", "negotiation", "role_fit")


def close_idle_sessions(db: Session, *, now: datetime | None = None) -> list[dict[str, Any]]:
    """Close open sessions with no activity for ``IDLE_DAYS``. Returns the
    closed sessions as ``{id, account_id, context, created_at, updated_at}``."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=IDLE_DAYS)
    rows = db.execute(
        update(CoachSession)
        .where(
            CoachSession.status == "open",
            CoachSession.context.in_(CONTEXTS),
            CoachSession.updated_at < cutoff,
        )
        # Explicit value overrides the column's onupdate=now().
        .values(status="closed", updated_at=CoachSession.updated_at)
        .returning(
            CoachSession.id,
            CoachSession.account_id,
            CoachSession.context,
            CoachSession.created_at,
            CoachSession.updated_at,
        )
        .execution_options(synchronize_session=False)
    ).mappings().all()
    db.commit()
    return [dict(r) for r in rows]


def _eligible_for_capture(db: Session, closed: dict[str, Any], now: datetime) -> bool:
    if closed["updated_at"] < now - timedelta(days=CAPTURE_MAX_IDLE_DAYS):
        return False
    consent = db.execute(
        select(Account.coach_consent_at).where(Account.id == closed["account_id"])
    ).scalar_one_or_none()
    if consent is None:
        return False
    newer = db.execute(
        select(CoachSession.id)
        .where(
            CoachSession.account_id == closed["account_id"],
            CoachSession.context == closed["context"],
            CoachSession.created_at > closed["created_at"],
        )
        .limit(1)
    ).first()
    return newer is None


def capture_idle_commitments(
    db: Session, closed: list[dict[str, Any]], *, now: datetime | None = None
) -> dict[str, int]:
    """Save the closing commitment of sessions just closed for idleness.
    Returns counts: ``captured`` (a commitment was saved), ``none`` (the model
    found no commitment, or nothing to read), ``skipped`` (a guard said no, or
    over the nightly limit) and ``failed``."""
    from app.agents.coach_commitment import capture_commitment

    now = now or datetime.now(UTC)
    counts = {"captured": 0, "none": 0, "skipped": 0, "failed": 0}
    attempts = 0
    for c in closed:
        if attempts >= CAPTURE_LIMIT or not _eligible_for_capture(db, c, now):
            counts["skipped"] += 1
            continue
        session = db.get(CoachSession, c["id"])
        if session is None:
            counts["skipped"] += 1
            continue
        attempts += 1
        try:
            row = capture_commitment(db, UUID(str(c["account_id"])), c["context"], session)
            counts["captured" if row is not None else "none"] += 1
        except Exception:
            # LLMError, BudgetExceeded or anything else: one session's failure
            # never stops the rest, and the session stays closed regardless.
            db.rollback()
            counts["failed"] += 1
            log.warning("idle close: commitment capture failed for session %s",
                        c["id"], exc_info=True)
    return counts
