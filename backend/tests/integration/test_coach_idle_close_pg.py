"""Nightly close of coach sessions idle for 7 days (2026-12-07)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from app import cron
from app.db import SessionLocal
from app.models.account import Account
from app.models.coach_session import CoachSession
from app.services.coach_idle import close_idle_sessions

pytestmark = pytest.mark.pg_integration

NOW = datetime.now(UTC)


def _session(db, acct, context: str, status: str, idle_days: float) -> CoachSession:
    s = CoachSession(account_id=acct.id, context=context, status=status)
    db.add(s)
    db.commit()
    db.execute(
        text("UPDATE coach_sessions SET updated_at = :t WHERE id = :id"),
        {"t": NOW - timedelta(days=idle_days), "id": str(s.id)},
    )
    db.commit()
    return s


@pytest.fixture()
def db():
    s = SessionLocal()
    acct = Account(email=f"idle-close-{uuid4().hex[:10]}@example.test")
    s.add(acct)
    s.commit()
    try:
        yield s, acct
    finally:
        s.rollback()
        s.execute(text("DELETE FROM coach_sessions WHERE account_id = :id"), {"id": str(acct.id)})
        s.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(acct.id)})
        s.commit()
        s.close()


def _state(db, s) -> tuple[str, datetime]:
    row = db.execute(
        text("SELECT status, updated_at FROM coach_sessions WHERE id = :id"), {"id": str(s.id)}
    ).one()
    return row[0], row[1]


def test_closes_week_old_sessions_and_keeps_last_activity(db) -> None:
    db, acct = db
    stale = _session(db, acct, "career_base", "open", 8)
    _, before = _state(db, stale)
    assert close_idle_sessions(db, now=NOW) >= 1
    status, after = _state(db, stale)
    assert status == "closed"
    assert after == before  # the session list still sorts by real activity


def test_leaves_recent_and_closed_sessions(db) -> None:
    db, acct = db
    recent = _session(db, acct, "coach", "open", 6)
    closed = _session(db, acct, "coach", "closed", 30)
    close_idle_sessions(db, now=NOW)
    assert _state(db, recent)[0] == "open"
    assert _state(db, closed)[0] == "closed"


def test_cron_step_reports_ok(db) -> None:
    db, acct = db
    _session(db, acct, "role_fit", "open", 10)
    assert cron.run_close_idle_sessions_step(db) == "ok"
