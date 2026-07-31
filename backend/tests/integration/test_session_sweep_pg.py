"""Real-Postgres integration test: GET /auth/sessions sweeps idle sessions.

`_resolve_session` (app/api/deps.py) only marks an idle-past-14-day session
`revoked_at` lazily — when someone tries to reuse its cookie. A genuinely
abandoned session (old device, nobody ever retries it) never triggers that
path, so it would sit forever with `revoked_at IS NULL` and keep showing up
as "active" in Settings → Active sessions with a `last_seen_at` far past the
documented idle cutoff. `list_sessions` proactively sweeps the current
account's own stale rows on every listing so the page people actually check
this on is where staleness gets cleaned up.

Runs ONLY in the CI `backend-pg` job (marker `pg_integration`): AuthSession
uses Postgres-only types (UUID, INET) that SQLite can't reproduce.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.api.auth import list_sessions
from app.api.deps import _IDLE_TIMEOUT
from app.db import SessionLocal
from app.models.account import Account
from app.models.auth_event import AuthEvent
from app.models.auth_session import AuthSession

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


class _FakeReq:
    headers: dict = {}

    class client:  # noqa: N801 — mimics starlette Request.client.host
        host = "203.0.113.7"

    class state:  # noqa: N801 — mimics starlette Request.state (no request_id set)
        pass


def test_list_sessions_sweeps_stale_and_excludes_from_result(db) -> None:
    now = datetime.now(UTC)
    idle = now - _IDLE_TIMEOUT - timedelta(days=1)

    acct = Account(email=f"sweep-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    aid = acct.id

    current = AuthSession(account_id=aid, created_at=now, last_seen_at=now)
    stale = AuthSession(account_id=aid, created_at=idle, last_seen_at=idle)
    db.add_all([current, stale])
    db.commit()
    stale_id = stale.id

    out = list_sessions(_FakeReq(), current=current, db=db)

    assert [r.id for r in out] == [current.id], (
        "the stale, never-touched-again session should be swept out of the list"
    )

    db.expire_all()
    swept_row = db.get(AuthSession, stale_id)
    assert swept_row.revoked_at is not None, "stale session was not marked revoked"

    event = db.execute(
        select(AuthEvent).where(
            AuthEvent.account_id == aid, AuthEvent.event_type == "session_idle_expired"
        )
    ).scalar_one_or_none()
    assert event is not None and event.meta.get("count") == 1

    db.delete(db.get(Account, aid))
    db.commit()


def test_list_sessions_no_sweep_event_when_nothing_stale(db) -> None:
    now = datetime.now(UTC)
    acct = Account(email=f"sweep-clean-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    aid = acct.id

    current = AuthSession(account_id=aid, created_at=now, last_seen_at=now)
    db.add(current)
    db.commit()

    out = list_sessions(_FakeReq(), current=current, db=db)
    assert [r.id for r in out] == [current.id]

    event = db.execute(
        select(AuthEvent).where(
            AuthEvent.account_id == aid, AuthEvent.event_type == "session_idle_expired"
        )
    ).scalar_one_or_none()
    assert event is None, "no sweep event should be emitted when nothing was stale"

    db.delete(db.get(Account, aid))
    db.commit()
