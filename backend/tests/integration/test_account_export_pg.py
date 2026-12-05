"""Real-Postgres round trip of GET /accounts/me/export (schema v8)."""
from __future__ import annotations

import json
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.api.accounts import export_account
from app.db import SessionLocal
from app.models.account import Account
from app.models.coach_session import CoachSession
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


@pytest.fixture()
def account(db):
    a = Account(email=f"export-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


def test_export_includes_coach_sessions_and_mood(db, account) -> None:
    db.add(MoodLog(account_id=account.id, score=3, note="tired"))
    db.add(
        CoachSession(
            account_id=account.id,
            messages=[{"role": "user", "content": "hello coach"}],
        )
    )
    db.commit()

    resp = export_account(aid=account.id, db=db)
    data = json.loads(resp.body)

    assert data["schema_version"] == 8
    assert data["mood_logs"][0]["note"] == "tired"
    assert data["coach_sessions"][0]["messages"][0]["content"] == "hello coach"
    for key in (
        "weekly_reflections", "mock_interviews", "career_roles", "achievement_items",
        "coach_proposals", "feedback", "practice_actions", "pay_survey",
        "withdrawal_requests", "coach_memory_digests",
    ):
        assert data[key] == []
    assert data["linkedin_profile"] is None
    assert data["career_brief"] is None
    assert "_job_events" not in data
