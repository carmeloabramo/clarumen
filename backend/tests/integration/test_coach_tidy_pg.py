"""Real-Postgres tests for the coach's tidy-up cards (MCP plan PR 13, 0295).

Detection (duplicate jobs, stale notes, unanswered preference suggestions),
filing them as pending proposals on a new session, the coach addendum, and
the accept/reject paths.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

import app.api.coach as coach_api
from app.db import SessionLocal
from app.models.account import Account
from app.models.capture import UserNote
from app.models.coach_extraction import CoachExtractionProposal
from app.models.coach_session import CoachSession
from app.models.job import Job
from app.models.profile_preference import ProfilePreference
from app.services import coach_tidy

pytestmark = pytest.mark.pg_integration

OLD = datetime.now(UTC) - timedelta(days=400)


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
    a = Account(email=f"coach-tidy-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


def _job(db, account, *, url="", status="to_assess", title="Data Lead", company="Adyen",
         created=None) -> Job:
    j = Job(account_id=account.id, title=title, company=company, source_url=url,
            raw_text="x" * 20, status=status)
    db.add(j)
    db.flush()
    if created:
        j.created_at = created
    db.commit()
    return j


def _session(db, account, context="coach") -> CoachSession:
    s = CoachSession(account_id=account.id, messages=[], context=context)
    db.add(s)
    db.commit()
    return s


def _offer(db, account, context="coach") -> tuple[CoachSession, list[CoachExtractionProposal]]:
    s = _session(db, account, context)
    rows = coach_tidy.offer(db, s)
    db.commit()
    return s, rows


def test_duplicate_by_link_drops_newer_to_assess_copy(db, account):
    keep = _job(db, account, url="https://boards.greenhouse.io/adyen/jobs/123",
                status="applied", created=datetime.now(UTC) - timedelta(days=5))
    dup = _job(db, account, url="https://job-boards.greenhouse.io/adyen/jobs/123?utm=x")
    note = UserNote(account_id=account.id, job_id=dup.id, body="Recruiter is Ana", source="app")
    db.add(note)
    db.commit()

    _, rows = _offer(db, account)
    assert [(r.field, r.target_id) for r in rows] == [("duplicate_job", dup.id)]
    payload = json.loads(rows[0].proposed_value)
    assert payload["keep_id"] == str(keep.id) and payload["matched_on"] == "link"

    coach_api.accept_proposal(rows[0].id, account=account, db=db)
    assert db.get(Job, dup.id) is None
    db.refresh(note)
    assert note.job_id == keep.id  # the note moved instead of cascading away


def test_duplicate_skips_when_both_copies_moved_on(db, account):
    _job(db, account, url="https://jobs.lever.co/acme/abc", status="applied")
    _job(db, account, url="https://jobs.lever.co/acme/abc", status="interview")
    _, rows = _offer(db, account)
    assert rows == []


def test_duplicate_by_title_company_within_window(db, account):
    _job(db, account, title="Head of Data", company="Acme Robotics",
         created=datetime.now(UTC) - timedelta(days=10))
    dup = _job(db, account, title="head of data", company="ACME robotics!")
    _job(db, account, title="Head of Data", company="Other")
    _, rows = _offer(db, account)
    assert [r.target_id for r in rows] == [dup.id]


def test_stale_note_and_pending_preference(db, account):
    stale = UserNote(account_id=account.id, body="old thoughts", source="mcp")
    fresh = UserNote(account_id=account.id, body="new thoughts", source="mcp")
    pref = ProfilePreference(account_id=account.id, text="No relocation", status="suggested",
                             origin="nightly", evidence=[])
    new_pref = ProfilePreference(account_id=account.id, text="Remote only", status="suggested",
                                 origin="nightly", evidence=[])
    db.add_all([stale, fresh, pref, new_pref])
    db.flush()
    stale.updated_at = OLD
    pref.created_at = datetime.now(UTC) - timedelta(days=10)
    db.commit()

    s, rows = _offer(db, account)
    assert {(r.field, r.target_id) for r in rows} == {
        ("stale_note", stale.id), ("pending_preference", pref.id),
    }

    block = coach_tidy.addendum_block(db, s)
    assert block and "TIDY-UP CARDS" in block and "No relocation" in block
    assert "old thoughts" not in block  # note text never reaches the prompt

    by_field = {r.field: r for r in rows}
    coach_api.accept_proposal(by_field["stale_note"].id, account=account, db=db)
    assert db.get(UserNote, stale.id) is None
    coach_api.reject_proposal(by_field["pending_preference"].id, aid=account.id, db=db)
    db.refresh(pref)
    assert pref.status == "dismissed"
    assert coach_tidy.addendum_block(db, s) is None


def test_not_offered_again_after_keep_and_not_in_decision_contexts(db, account):
    note = UserNote(account_id=account.id, body="old", source="app")
    db.add(note)
    db.flush()
    note.updated_at = OLD
    db.commit()

    _, rows = _offer(db, account, context="offer_decision")
    assert rows == []

    _, rows = _offer(db, account)
    assert len(rows) == 1
    # A second session while the card is pending: no duplicate card.
    _, again = _offer(db, account)
    assert again == []
    coach_api.reject_proposal(rows[0].id, aid=account.id, db=db)
    _, later = _offer(db, account)
    assert later == []
    assert db.get(UserNote, note.id) is not None


def test_cap_and_round_robin(db, account):
    for i in range(5):
        n = UserNote(account_id=account.id, body=f"n{i}", source="app")
        db.add(n)
        db.flush()
        n.updated_at = OLD
    _job(db, account, url="https://jobs.ashbyhq.com/acme/1",
         created=datetime.now(UTC) - timedelta(days=2))
    _job(db, account, url="https://jobs.ashbyhq.com/acme/1")
    db.commit()
    _, rows = _offer(db, account)
    assert len(rows) == coach_tidy.MAX_ITEMS
    assert [r.field for r in rows][0] == "duplicate_job"


def test_accept_after_change_elsewhere_is_409(db, account):
    _job(db, account, url="https://jobs.lever.co/acme/z",
         created=datetime.now(UTC) - timedelta(days=2))
    dup = _job(db, account, url="https://jobs.lever.co/acme/z")
    _, rows = _offer(db, account)
    dup.status = "applied"
    db.commit()
    with pytest.raises(HTTPException) as exc:
        coach_api.accept_proposal(rows[0].id, account=account, db=db)
    assert exc.value.status_code == 409
    db.rollback()
    assert db.get(Job, dup.id) is not None
    assert db.execute(
        select(CoachExtractionProposal.status).where(CoachExtractionProposal.id == rows[0].id)
    ).scalar() == "expired"  # retired, leaves the sheet
