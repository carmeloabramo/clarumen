"""Real-Postgres tests for Home next steps (services/next_steps.py) and the
"done for now" snooze (POST /jobs/{id}/next-step/snooze, migration 0281).

Synthetic accounts and jobs only.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.api.jobs import NextStepSnoozeIn, StatusUpdate, snooze_next_step, update_status
from app.db import SessionLocal
from app.models.account import Account
from app.models.job import Job, JobEvent
from app.services import next_steps

pytestmark = pytest.mark.pg_integration

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=UTC)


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
    a = Account(email=f"next-steps-it-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


def _job(db, account, *, status: str, entered_days_ago: int | None = None, **kw) -> Job:
    j = Job(account_id=account.id, title=kw.pop("title", "Data Lead"),
            company=kw.pop("company", "Acme"), status=status, **kw)
    db.add(j)
    db.flush()
    if entered_days_ago is not None:
        db.add(JobEvent(
            job_id=j.id, event_type="status_change",
            payload_json={"from": "to_assess", "to": status},
            created_at=NOW - timedelta(days=entered_days_ago),
        ))
    db.commit()
    return j


def _kinds(db, account, paid=True):
    steps = next_steps.compute(db, account.id, paid=paid, now=NOW)
    return [(s["kind"], s["company"]) for s in steps]


def test_follow_up_after_ten_days_only(db, account) -> None:
    _job(db, account, status="applied", entered_days_ago=12, company="Old")
    _job(db, account, status="applied", entered_days_ago=3, company="Recent")
    assert _kinds(db, account) == [("follow_up", "Old")]
    assert next_steps.compute(db, account.id, paid=True, now=NOW)[0]["days"] == 12


def test_reapplied_job_uses_latest_move_not_first_applied_at(db, account) -> None:
    # applied_at is from months ago, but the job re-entered Applied 2 days ago.
    _job(db, account, status="applied", entered_days_ago=2,
         applied_at=NOW - timedelta(days=90))
    assert _kinds(db, account) == []


def test_interview_prep_is_paid_only_and_needs_empty_prep(db, account) -> None:
    _job(db, account, status="interview", entered_days_ago=1, company="NoPrep")
    _job(db, account, status="interview", entered_days_ago=1, company="HasPrep",
         interview_prep_md="## Likely questions")
    assert _kinds(db, account, paid=True) == [("interview_prep", "NoPrep")]
    assert _kinds(db, account, paid=False) == []


def test_decide_after_report_ready_seven_days(db, account) -> None:
    _job(db, account, status="to_assess", company="Ready",
         assessment_status="succeeded", assessment_at=NOW - timedelta(days=8))
    _job(db, account, status="to_assess", company="Fresh",
         assessment_status="succeeded", assessment_at=NOW - timedelta(days=2))
    _job(db, account, status="to_assess", company="Failed",
         assessment_status="failed", assessment_at=NOW - timedelta(days=20))
    assert _kinds(db, account) == [("decide", "Ready")]


def test_ranking_and_cap(db, account) -> None:
    _job(db, account, status="to_assess", company="D1",
         assessment_status="succeeded", assessment_at=NOW - timedelta(days=30))
    _job(db, account, status="applied", entered_days_ago=11, company="F-newer")
    _job(db, account, status="applied", entered_days_ago=20, company="F-older")
    _job(db, account, status="interview", entered_days_ago=1, company="I")
    assert _kinds(db, account) == [
        ("interview_prep", "I"), ("follow_up", "F-older"), ("follow_up", "F-newer"),
    ]


def test_snooze_hides_until_status_change(db, account) -> None:
    j = _job(db, account, status="applied", entered_days_ago=15)
    snooze_next_step(j.id, NextStepSnoozeIn(kind="follow_up"), aid=account.id, db=db)
    db.refresh(j)
    until = j.next_step_snoozed_until
    assert until is not None
    assert timedelta(days=9) < until - datetime.now(UTC) <= timedelta(days=10)
    assert next_steps.compute(db, account.id, paid=True) == []
    # Expired snooze shows the step again.
    later = datetime.now(UTC) + timedelta(days=11)
    assert len(next_steps.compute(db, account.id, paid=True, now=later)) == 1
    # A status change clears the snooze.
    update_status(j.id, StatusUpdate(status="interview"), aid=account.id, db=db)
    db.refresh(j)
    assert j.next_step_snoozed_until is None


def test_other_accounts_jobs_are_ignored(db, account) -> None:
    other = Account(email=f"next-steps-other-{uuid4().hex[:10]}@example.test")
    db.add(other)
    db.commit()
    try:
        _job(db, other, status="applied", entered_days_ago=30)
        assert _kinds(db, account) == []
    finally:
        db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(other.id)})
        db.commit()
