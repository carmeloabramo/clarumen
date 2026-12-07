"""Real-Postgres tests for playback mode (migration 0273).

- the migration seeds `coach_playback_addendum` and the switch column;
- `get_coach_config` reads the switch;
- `_store_depth_hint` writes the hint onto the latest assistant message and
  commits only that (the reserved coach_sessions unit was rolled back first).
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.agents import get_prompt
from app.api.coach import _store_depth_hint
from app.db import SessionLocal
from app.models.account import Account
from app.models.coach_session import CoachSession
from app.models.platform import PlatformConfig
from app.services.coach_config import get_coach_config
from app.services.coach_playback import PLAYBACK_PROMPT_KIND

pytestmark = pytest.mark.pg_integration

_NOW = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


@pytest.fixture()
def account(db):
    acct = Account(
        email=f"playback-it-{uuid4().hex[:10]}@example.test",
        coach_consent_at=_NOW - timedelta(days=1),
    )
    db.add(acct)
    db.commit()
    yield acct
    db.execute(text("DELETE FROM coach_sessions WHERE account_id = :a"), {"a": acct.id})
    db.execute(text("DELETE FROM accounts WHERE id = :a"), {"a": acct.id})
    db.commit()


def test_migration_seeds_the_playback_prompt(db) -> None:
    body = get_prompt(db, PLAYBACK_PROMPT_KIND)
    assert "PLAYBACK MODE" in body
    assert "<<ready>>" in body


def test_switch_defaults_off_and_is_read_by_coach_config(db) -> None:
    row = db.get(PlatformConfig, 1)
    if row is None:
        row = PlatformConfig(id=1, global_daily_budget_cents=0, account_daily_budget_cents=0)
        db.add(row)
        db.commit()
    before = row.coach_auto_synthesis
    try:
        row.coach_auto_synthesis = False
        db.commit()
        assert get_coach_config(db).auto_synthesis is False
        row.coach_auto_synthesis = True
        db.commit()
        assert get_coach_config(db).auto_synthesis is True
    finally:
        row.coach_auto_synthesis = before
        db.commit()


def test_store_depth_hint_marks_the_latest_assistant_message(db, account) -> None:
    session = CoachSession(
        account_id=account.id,
        context="coach",
        messages=[
            {"role": "user", "content": "one"},
            {"role": "assistant", "content": "first", "stage": "goal"},
            {"role": "user", "content": "two"},
            {"role": "assistant", "content": "Let me reflect back.", "stage": "options",
             "ready": True},
        ],
    )
    db.add(session)
    db.commit()

    _store_depth_hint(
        db, session.id, {"error": "insufficient_depth", "user_hint": "Name a trade-off."}, "x"
    )

    db.expire_all()
    fresh = db.get(CoachSession, session.id)
    assert fresh is not None
    assert fresh.messages[3]["depth_hint"] == "Name a trade-off."
    assert "depth_hint" not in fresh.messages[1]
    assert fresh.phase == "chat"
    assert fresh.synthesis is None


def test_store_depth_hint_falls_back_to_the_built_message(db, account) -> None:
    session = CoachSession(
        account_id=account.id,
        context="coach",
        messages=[{"role": "user", "content": "u"}, {"role": "assistant", "content": "a"}],
    )
    db.add(session)
    db.commit()

    _store_depth_hint(db, session.id, {"error": "insufficient_depth"}, "Tell me more about X.")

    db.expire_all()
    assert db.get(CoachSession, session.id).messages[1]["depth_hint"] == "Tell me more about X."


def test_failed_auto_playback_does_not_spend_the_free_allowance(db, account) -> None:
    """Mirrors the auto insufficient_depth path: reserve the coach_sessions
    unit, roll back, then store the hint. The counter must be unchanged."""
    from app.services.quotas import reserve_quota

    session = CoachSession(
        account_id=account.id,
        context="coach",
        messages=[{"role": "user", "content": "u"}, {"role": "assistant", "content": "a"}],
    )
    db.add(session)
    db.commit()
    before = db.get(Account, account.id).lifetime_coach_sessions or 0

    reserve_quota(db, account.id, "coach_sessions", account=db.get(Account, account.id))
    db.rollback()
    _store_depth_hint(db, session.id, {"user_hint": "hint"}, "x")

    db.expire_all()
    assert (db.get(Account, account.id).lifetime_coach_sessions or 0) == before
    assert db.get(CoachSession, session.id).messages[1]["depth_hint"] == "hint"
