"""Real-Postgres integration test: the session idle window actually slides.

The 14-day idle timeout in ``app/api/deps.py`` is meant to be a *sliding*
window — every authenticated request bumps ``auth_sessions.last_seen_at`` so an
active user never expires. The bump used to be a bare ``db.flush()``, but
``get_db()`` never commits (it only yields + closes), so on read-only endpoints
the flushed bump was rolled back on session close. That silently froze the
window at the session's last *write*, turning "14-day idle (sliding)" into
"14 days since your last write action". ``_resolve_session`` now commits the
bump on its own.

These tests pin three invariants:
  - a resolve past the debounce window advances ``last_seen_at`` *durably*
    (a subsequent rollback — what get_db effectively does for a read-only
    request — must NOT revert it). Pre-fix this fails; post-fix it passes.
  - a resolve inside the debounce window does not write at all.
  - a resolve past the 14-day idle window marks the row `revoked_at`
    durably (not just an in-memory rejection) — see
    `test_idle_session_is_marked_revoked_on_resolve`.

Runs ONLY in the CI ``backend-pg`` job (marker ``pg_integration``): AuthSession
uses Postgres-only types (UUID, INET) that SQLite can't reproduce. Assumes
migrations applied.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.api.deps import _LAST_SEEN_DEBOUNCE, _resolve_session
from app.db import SessionLocal
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.services.session import encode_session

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def test_last_seen_bump_survives_request_rollback(db) -> None:
    """A read-only resolve persists the last_seen_at bump (sliding window)."""
    now = datetime.now(UTC)
    # Older than the debounce window so the bump fires; well inside the
    # 14-day idle window so the session is still valid.
    stale = now - timedelta(minutes=5)

    acct = Account(email=f"idle-slide-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    aid = acct.id

    session = AuthSession(account_id=aid, created_at=stale, last_seen_at=stale)
    db.add(session)
    db.commit()
    sid = session.id
    before = session.last_seen_at

    token = encode_session(str(sid))
    row = _resolve_session(token, db)
    assert row is not None, "a valid, non-idle session should resolve"

    # Simulate request teardown: a read-only endpoint commits nothing, and
    # get_db rolls back + closes. The bump must survive because
    # _resolve_session committed it on its own. (Pre-fix, a bare flush()
    # would be reverted by this rollback and the assertion below would fail.)
    db.rollback()
    db.expire_all()

    after = db.get(AuthSession, sid).last_seen_at
    assert after > before, (
        "last_seen_at did not advance durably — the sliding idle window is "
        "frozen (the bump was rolled back instead of committed)"
    )

    # Cleanup (Account CASCADE wipes the session row).
    db.delete(db.get(Account, aid))
    db.commit()


def test_idle_session_is_marked_revoked_on_resolve(db) -> None:
    """A session idle past the 14-day window gets `revoked_at` set durably,
    not just rejected in-memory.

    Before this fix, `_resolve_session` returned None on idle timeout
    without touching the row — functionally rejected, but the row sat
    forever with `revoked_at IS NULL`, so it kept showing up as "active"
    in `GET /auth/sessions` (Settings) despite being unusable. This pins
    the write actually lands and survives a request-teardown rollback,
    same durability contract as the last_seen_at bump above.
    """
    from app.api.deps import _IDLE_TIMEOUT

    now = datetime.now(UTC)
    idle = now - _IDLE_TIMEOUT - timedelta(days=1)

    acct = Account(email=f"idle-expire-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    aid = acct.id

    session = AuthSession(account_id=aid, created_at=idle, last_seen_at=idle)
    db.add(session)
    db.commit()
    sid = session.id

    token = encode_session(str(sid))
    row = _resolve_session(token, db)
    assert row is None, "an idle-expired session must not resolve"

    db.rollback()
    db.expire_all()
    after = db.get(AuthSession, sid)
    assert after.revoked_at is not None, (
        "idle-expired session was rejected but never marked revoked — "
        "it would still show as active in the Settings sessions list"
    )

    db.delete(db.get(Account, aid))
    db.commit()


def test_resolve_respects_debounce(db) -> None:
    """A resolve inside the debounce window does not write last_seen_at."""
    now = datetime.now(UTC)
    # Inside the 60s debounce window: the bump must NOT fire.
    fresh = now - (_LAST_SEEN_DEBOUNCE / 2)

    acct = Account(email=f"idle-debounce-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    aid = acct.id

    session = AuthSession(account_id=aid, created_at=fresh, last_seen_at=fresh)
    db.add(session)
    db.commit()
    sid = session.id
    before = session.last_seen_at

    token = encode_session(str(sid))
    row = _resolve_session(token, db)
    assert row is not None

    db.rollback()
    db.expire_all()
    after = db.get(AuthSession, sid).last_seen_at
    assert after == before, "last_seen_at advanced inside the debounce window"

    # Cleanup (Account CASCADE wipes the session row).
    db.delete(db.get(Account, aid))
    db.commit()
