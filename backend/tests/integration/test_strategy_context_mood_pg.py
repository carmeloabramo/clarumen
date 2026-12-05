"""Real-Postgres integration test: document agents never see mood data.

`_strategy_context(include_mood=False)` must leave out the mood logs and the
weekly reflection (Phase 2 PR 11 of the Dec 2026 prompt fix plan). The coach
keeps the default and still sees them.

Runs ONLY in the CI `backend-pg` job (marker `pg_integration`).
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.agents import _strategy_context
from app.db import SessionLocal
from app.models.account import Account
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


def test_include_mood_false_leaves_out_mood(db) -> None:
    acct = Account(email=f"strategy-mood-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    db.add(MoodLog(account_id=acct.id, score=2, note="rough week, private note"))
    db.commit()

    with_mood = _strategy_context(db, acct.id)
    without = _strategy_context(db, acct.id, include_mood=False)

    assert "Current emotional state" in with_mood
    assert "rough week, private note" in with_mood
    assert "Current emotional state" not in without
    assert "rough week, private note" not in without

    db.delete(db.get(Account, acct.id))
    db.commit()
