"""Nightly close of coach sessions idle for 7 days (2026-12-07), and the
closing-commitment capture for recent ones (2026-12-08)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from app import cron
from app.db import SessionLocal
from app.models.account import Account
from app.models.coach_session import CoachSession
from app.services.coach_idle import capture_idle_commitments, close_idle_sessions

pytestmark = pytest.mark.pg_integration

NOW = datetime.now(UTC)


def _session(
    db, acct, context: str, status: str, idle_days: float, talk: bool = False
) -> CoachSession:
    msgs = [{"role": "user", "content": "I'll message the recruiter by Friday."}] if talk else []
    s = CoachSession(account_id=acct.id, context=context, status=status, messages=msgs)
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
    acct = Account(email=f"idle-close-{uuid4().hex[:10]}@example.test", coach_consent_at=NOW)
    s.add(acct)
    s.commit()
    try:
        yield s, acct
    finally:
        s.rollback()
        for table in ("coach_commitments", "coach_sessions"):
            s.execute(text(f"DELETE FROM {table} WHERE account_id = :id"), {"id": str(acct.id)})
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
    assert stale.id in {c["id"] for c in close_idle_sessions(db, now=NOW)}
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


_COMMITMENT = '{"commitment": {"next_step": "Message the recruiter", "due": "Friday"}}'


@pytest.fixture()
def fake_model(monkeypatch):
    calls: list[str] = []

    def _call(kind, *a, **k):
        calls.append(kind)
        return _COMMITMENT

    monkeypatch.setattr("app.agents.coach_commitment.call", _call)
    monkeypatch.setattr("app.agents.coach_commitment.get_prompt", lambda db, kind: "prompt")
    return calls


def _commitments(db, acct) -> list[tuple[str, str]]:
    return [tuple(r) for r in db.execute(
        text("SELECT next_step, status FROM coach_commitments WHERE account_id = :id"),
        {"id": str(acct.id)},
    ).all()]


def test_recent_idle_session_gets_its_commitment(db, fake_model) -> None:
    db, acct = db
    s = _session(db, acct, "career_base", "open", 8, talk=True)
    closed = [c for c in close_idle_sessions(db, now=NOW) if c["id"] == s.id]
    counts = capture_idle_commitments(db, closed, now=NOW)
    assert counts["captured"] == 1
    assert _commitments(db, acct) == [("Message the recruiter", "open")]


def test_old_backlog_session_is_closed_without_a_commitment(db, fake_model) -> None:
    db, acct = db
    s = _session(db, acct, "coach", "open", 60, talk=True)
    closed = [c for c in close_idle_sessions(db, now=NOW) if c["id"] == s.id]
    assert closed  # closed all the same
    counts = capture_idle_commitments(db, closed, now=NOW)
    assert counts["skipped"] == 1 and fake_model == []
    assert _commitments(db, acct) == []


def test_older_session_never_supersedes_a_newer_one(db, fake_model) -> None:
    db, acct = db
    old = _session(db, acct, "coach", "open", 9, talk=True)
    _session(db, acct, "coach", "open", 1, talk=True)  # newer, still active
    closed = [c for c in close_idle_sessions(db, now=NOW) if c["id"] == old.id]
    counts = capture_idle_commitments(db, closed, now=NOW)
    assert counts["skipped"] == 1 and fake_model == []


def test_no_consent_no_capture(db, fake_model) -> None:
    db, acct = db
    acct.coach_consent_at = None
    db.commit()
    s = _session(db, acct, "coach", "open", 8, talk=True)
    closed = [c for c in close_idle_sessions(db, now=NOW) if c["id"] == s.id]
    assert capture_idle_commitments(db, closed, now=NOW)["skipped"] == 1
    assert fake_model == []


def test_a_failing_capture_does_not_stop_the_rest(db, monkeypatch) -> None:
    db, acct = db
    a = _session(db, acct, "coach", "open", 8, talk=True)
    b = _session(db, acct, "role_fit", "open", 8, talk=True)
    seen: list[str] = []

    def _call(kind, *args, **k):
        seen.append(kind)
        if len(seen) == 1:
            raise RuntimeError("provider down")
        return _COMMITMENT

    monkeypatch.setattr("app.agents.coach_commitment.call", _call)
    monkeypatch.setattr("app.agents.coach_commitment.get_prompt", lambda db, kind: "prompt")
    closed = [c for c in close_idle_sessions(db, now=NOW) if c["id"] in (a.id, b.id)]
    counts = capture_idle_commitments(db, closed, now=NOW)
    assert counts["failed"] == 1 and counts["captured"] == 1
