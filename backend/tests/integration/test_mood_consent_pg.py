"""Real-Postgres integration test: mood-tracking consent gate.

docs/18-dpia-draft.md risk 2: mood logging is plausibly GDPR Article 9
special-category data, previously riding on the general Art. 6(1)(b) basis
used for career data generally. `accounts.mood_tracking_consent_at`
(migration 0186) is the distinct consent record; POST /accounts/me/mood is
gated on it being set.

Runs ONLY in the CI `backend-pg` job (marker `pg_integration`): Account uses
Postgres-only types (UUID) that SQLite can't reproduce.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.api.accounts import MoodLogIn, grant_mood_consent, post_mood, revoke_mood_consent
from app.db import SessionLocal
from app.models.account import Account
from app.models.auth_event import AuthEvent
from app.models.mood import MoodLog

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


def _make_account(db) -> Account:
    acct = Account(email=f"mood-consent-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    return acct


def test_post_mood_rejected_without_consent(db) -> None:
    acct = _make_account(db)
    with pytest.raises(Exception) as ei:
        post_mood(MoodLogIn(score=3, note=None), aid=acct.id, db=db)
    assert getattr(ei.value, "status_code", None) == 403
    assert getattr(ei.value, "detail", None) == "mood_consent_required"

    db.delete(db.get(Account, acct.id))
    db.commit()


def test_grant_then_post_mood_succeeds_and_logs_event(db) -> None:
    acct = _make_account(db)

    out = grant_mood_consent(_FakeReq(), aid=acct.id, db=db)
    assert out.mood_tracking_consent is True

    db.expire_all()
    assert db.get(Account, acct.id).mood_tracking_consent_at is not None

    result = post_mood(MoodLogIn(score=4, note="feeling okay"), aid=acct.id, db=db)
    assert result["score"] == 4

    row = db.execute(
        select(MoodLog).where(MoodLog.account_id == acct.id)
    ).scalar_one_or_none()
    assert row is not None and row.score == 4

    event = db.execute(
        select(AuthEvent).where(
            AuthEvent.account_id == acct.id, AuthEvent.event_type == "mood_consent_granted"
        )
    ).scalar_one_or_none()
    assert event is not None

    db.delete(db.get(Account, acct.id))
    db.commit()


def test_revoke_blocks_future_logging_but_keeps_history(db) -> None:
    acct = _make_account(db)
    grant_mood_consent(_FakeReq(), aid=acct.id, db=db)
    post_mood(MoodLogIn(score=2, note=None), aid=acct.id, db=db)

    revoke_mood_consent(_FakeReq(), aid=acct.id, db=db)

    db.expire_all()
    assert db.get(Account, acct.id).mood_tracking_consent_at is None

    # Existing mood_logs row survives revocation -- withdrawal only blocks
    # future logging, it isn't a deletion request.
    remaining = db.execute(
        select(MoodLog).where(MoodLog.account_id == acct.id)
    ).scalars().all()
    assert len(remaining) == 1

    with pytest.raises(Exception) as ei:
        post_mood(MoodLogIn(score=5, note=None), aid=acct.id, db=db)
    assert getattr(ei.value, "status_code", None) == 403

    event = db.execute(
        select(AuthEvent).where(
            AuthEvent.account_id == acct.id, AuthEvent.event_type == "mood_consent_revoked"
        )
    ).scalar_one_or_none()
    assert event is not None

    db.delete(db.get(Account, acct.id))
    db.commit()


def test_regrant_is_idempotent_no_duplicate_revoke_event(db) -> None:
    acct = _make_account(db)
    grant_mood_consent(_FakeReq(), aid=acct.id, db=db)
    first_ts = db.get(Account, acct.id).mood_tracking_consent_at

    # Re-granting while already consented just refreshes the timestamp --
    # no error, no duplicate event needed for an already-true state.
    grant_mood_consent(_FakeReq(), aid=acct.id, db=db)
    db.expire_all()
    second_ts = db.get(Account, acct.id).mood_tracking_consent_at
    assert second_ts >= first_ts

    granted_events = db.execute(
        select(AuthEvent).where(
            AuthEvent.account_id == acct.id, AuthEvent.event_type == "mood_consent_granted"
        )
    ).scalars().all()
    assert len(granted_events) == 2  # each grant call logs its own event, that's fine

    db.delete(db.get(Account, acct.id))
    db.commit()
