"""Real-Postgres integration tests for the auth-data retention sweep.

services/retention.py implements the 90-day policies documented in
docs/06-auth.md and the auth_events / auth_sessions model docstrings but
previously never scheduled: anonymise old auth_events (account_id -> NULL)
and delete long-revoked sessions.

Runs ONLY in the CI `backend-pg` job (marker `pg_integration`): the models use
Postgres-only types (INET, JSONB) and the sweep relies on real DELETE/UPDATE
rowcounts, neither of which SQLite reproduces. Assumes migrations applied.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.db import SessionLocal
from app.models.account import Account
from app.models.auth_event import AuthEvent
from app.models.auth_session import AuthSession
from app.services import retention

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def test_sweep_anonymises_old_events_and_deletes_old_revoked_sessions(db) -> None:
    now = datetime.now(UTC)
    old = now - timedelta(days=120)
    recent = now - timedelta(days=10)

    acct = Account(email=f"retention-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    aid = acct.id

    old_event = AuthEvent(
        account_id=aid, event_type="verify_success", created_at=old
    )
    recent_event = AuthEvent(
        account_id=aid, event_type="verify_success", created_at=recent
    )
    old_revoked = AuthSession(
        account_id=aid, created_at=old, last_seen_at=old, revoked_at=old
    )
    recent_revoked = AuthSession(
        account_id=aid, created_at=recent, last_seen_at=recent, revoked_at=recent
    )
    live_session = AuthSession(account_id=aid, created_at=old, last_seen_at=now)
    db.add_all([old_event, recent_event, old_revoked, recent_revoked, live_session])
    db.commit()
    old_event_id = old_event.id
    recent_event_id = recent_event.id
    old_revoked_id = old_revoked.id
    recent_revoked_id = recent_revoked.id
    live_session_id = live_session.id

    counts = retention.sweep(db, now=now)

    assert counts["auth_events_anonymised"] >= 1
    assert counts["revoked_sessions_deleted"] >= 1

    db.expire_all()
    # Old event anonymised; recent event keeps its account link.
    assert db.get(AuthEvent, old_event_id).account_id is None
    assert db.get(AuthEvent, recent_event_id).account_id == aid
    # Old revoked session gone; recent-revoked and live sessions survive.
    assert db.get(AuthSession, old_revoked_id) is None
    assert db.get(AuthSession, recent_revoked_id) is not None
    assert db.get(AuthSession, live_session_id) is not None

    # Idempotent: a second pass over the same data changes nothing new.
    again = retention.sweep(db, now=now)
    assert again["auth_events_anonymised"] == 0
    assert again["revoked_sessions_deleted"] == 0

    # Cleanup (Account CASCADE wipes the remaining sessions/events).
    db.delete(db.get(Account, aid))
    db.commit()
