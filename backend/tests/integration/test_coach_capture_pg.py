"""Real-Postgres tests for coach parity with MCP (coach_extractor v5, 0294).

The model is faked; what is tested is everything around it: the extractor's
cleaning of the five new proposal kinds (job, outcome, credential, outside
test result, note) against the user's real rows, and the accept path that
writes each one where the app and the MCP tools write it.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text

import app.agents.coach_extractor as ce
import app.api.coach as coach_api
import app.api.jobs as jobs_api
from app.db import SessionLocal
from app.models.account import Account
from app.models.background import Credential
from app.models.capture import ExternalTestResult, UserNote
from app.models.coach_extraction import CoachExtractionProposal
from app.models.coach_session import CoachSession
from app.models.job import Job, JobEvent

pytestmark = pytest.mark.pg_integration

AD = (
    "Head of Data, Acme Robotics, Milan. You will lead a team of 8 analysts and "
    "engineers, own the data platform roadmap and report to the CTO."
)
ZERO = "00000000-0000-0000-0000-000000000000"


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
    a = Account(email=f"coach-capture-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


@pytest.fixture()
def job(db, account):
    j = Job(
        account_id=account.id, title="Quant Researcher", company="Optiver",
        source_url="https://example.test/optiver", raw_text="x" * 20, status="interview",
    )
    db.add(j)
    db.commit()
    return j


def _session(db, account, *user_turns: str) -> CoachSession:
    messages = []
    for turn in user_turns:
        messages += [{"role": "user", "content": turn}, {"role": "assistant", "content": "Ok."}]
    s = CoachSession(account_id=account.id, messages=messages)
    db.add(s)
    db.commit()
    return s


def _fake_model(monkeypatch, proposals: list[dict]) -> None:
    class _Messages:
        def create(self, **kwargs):
            return SimpleNamespace(
                content=[SimpleNamespace(text=json.dumps({"proposals": proposals}))],
                usage=SimpleNamespace(input_tokens=10, output_tokens=10),
            )

    monkeypatch.setattr(ce, "llm_configured", lambda: True)
    monkeypatch.setattr(ce, "get_prompt", lambda _db, _kind: "system")
    monkeypatch.setattr(ce, "make_sync_client", lambda **k: SimpleNamespace(messages=_Messages()))
    monkeypatch.setattr(ce, "_record_usage", lambda *a, **k: None)
    monkeypatch.setattr(ce.budget, "check", lambda *a, **k: None)


def _extract_and_store(db, account, session) -> list[CoachExtractionProposal]:
    rows = []
    for p in ce.extract_proposals(db, account.id, session.id):
        row = CoachExtractionProposal(account_id=account.id, coach_session_id=session.id, **p)
        db.add(row)
        rows.append(row)
    db.commit()
    return rows


def _accept(db, account, row):
    return coach_api.accept_proposal(row.id, account=account, db=db)


def test_extractor_input_lists_jobs_credentials_and_tests(db, account, job, monkeypatch):
    db.add(Credential(account_id=account.id, kind="certification", name="PMP", issuer="PMI"))
    db.commit()
    seen: list[str] = []

    class _Messages:
        def create(self, **kwargs):
            seen.append(kwargs["messages"][0]["content"])
            return SimpleNamespace(
                content=[SimpleNamespace(text='{"proposals": []}')],
                usage=SimpleNamespace(input_tokens=1, output_tokens=1),
            )

    _fake_model(monkeypatch, [])
    monkeypatch.setattr(ce, "make_sync_client", lambda **k: SimpleNamespace(messages=_Messages()))
    session = _session(db, account, "hello", "more")
    assert ce.extract_proposals(db, account.id, session.id) == []
    assert f"job_id: {job.id} | Quant Researcher at Optiver | status: interview" in seen[0]
    assert "- certification: PMP (PMI)" in seen[0]


def test_job_from_a_pasted_ad_is_copied_from_the_users_message(db, account, monkeypatch):
    session = _session(db, account, AD, "What do you think of this one?")
    _fake_model(monkeypatch, [{
        "intent": "add", "target": "jobs", "target_id": ZERO, "target_index": None,
        "value": {"from_message": True, "url": None, "title": "Head of Data",
                  "company": "Acme Robotics"},
        "source_message_index": 0, "rationale": "add job",
    }])
    [row] = _extract_and_store(db, account, session)
    assert json.loads(row.proposed_value)["text"] == AD

    monkeypatch.setattr(jobs_api.rate_limit, "check", lambda aid: None)
    monkeypatch.setattr(
        jobs_api.normalizer, "normalize_ad",
        lambda db, aid, raw: {"title": "Head of Data", "company": "Acme Robotics"},
    )
    out = _accept(db, account, row)
    assert out.status == "accepted"
    created = db.get(Job, out.target_id)
    assert created.raw_text == AD and created.account_id == account.id
    event = db.execute(select(JobEvent).where(JobEvent.job_id == created.id)).scalar_one()
    assert event.payload_json == {"source": "coach"}


def test_job_must_come_from_a_user_message(db, account, monkeypatch):
    session = _session(db, account, "short", "ok")
    _fake_model(monkeypatch, [{
        "intent": "add", "target": "jobs", "target_id": ZERO,
        "value": {"from_message": True}, "source_message_index": 1, "rationale": "r",
    }])
    assert _extract_and_store(db, account, session) == []  # [1] is the coach's turn


def test_outcome_moves_the_job_and_records_why(db, account, job, monkeypatch):
    session = _session(db, account, "Optiver turned me down after the final round", "sad")
    _fake_model(monkeypatch, [
        {"intent": "refine", "target": "jobs", "target_id": str(job.id),
         "value": {"status": "rejected", "outcome_reason": "after_interview",
                   "note": "Turned down after the final round"},
         "source_message_index": 0, "rationale": "r"},
        # incoherent pair: dropped
        {"intent": "refine", "target": "jobs", "target_id": str(job.id),
         "value": {"status": "offer", "outcome_reason": "after_cv"},
         "source_message_index": 0, "rationale": "r"},
        # unknown job: dropped
        {"intent": "refine", "target": "jobs", "target_id": str(uuid4()),
         "value": {"status": "rejected", "outcome_reason": "no_reply"},
         "source_message_index": 0, "rationale": "r"},
    ])
    [row] = _extract_and_store(db, account, session)
    _accept(db, account, row)
    db.refresh(job)
    assert (job.status, job.outcome_reason) == ("rejected", "after_interview")
    assert job.outcome_note == "Turned down after the final round"


def test_credential_test_result_and_notes_land_where_the_app_keeps_them(
    db, account, job, monkeypatch
):
    db.add(Credential(account_id=account.id, kind="course", name="Deep Learning", issuer="X"))
    db.commit()
    session = _session(db, account, "I got my AWS cert and did CliftonStrengths", "save this")
    _fake_model(monkeypatch, [
        {"intent": "add", "target": "credentials", "target_id": ZERO,
         "value": {"kind": "certification", "name": "AWS Solutions Architect",
                   "issuer": "Amazon", "issue_date": "2026-10"},
         "source_message_index": 0, "rationale": "r"},
        {"intent": "add", "target": "credentials", "target_id": ZERO,  # duplicate: dropped
         "value": {"kind": "course", "name": "deep learning"},
         "source_message_index": 0, "rationale": "r"},
        {"intent": "add", "target": "external_test_results", "target_id": ZERO,
         "value": {"test_name": "CliftonStrengths", "provider": "Gallup",
                   "taken_on": "2025-03-01", "summary": "Strategic, Achiever, Learner",
                   "scores": {"Strategic": 1}},
         "source_message_index": 0, "rationale": "r"},
        {"intent": "add", "target": "user_notes", "target_id": str(job.id),
         "value": {"text": "They care about people management."},
         "source_message_index": 2, "rationale": "r"},
        {"intent": "add", "target": "user_notes", "target_id": ZERO,
         "value": {"text": "I want to stay in Milan."},
         "source_message_index": 2, "rationale": "r"},
        {"intent": "remove", "target": "user_notes", "target_id": ZERO,  # not allowed
         "value": None, "source_message_index": 2, "rationale": "r"},
    ])
    rows = _extract_and_store(db, account, session)
    assert [r.target_table for r in rows] == [
        "credentials", "external_test_results", "user_notes", "user_notes"
    ]
    for r in rows:
        assert _accept(db, account, r).status == "accepted"

    cred = db.execute(
        select(Credential).where(Credential.account_id == account.id, Credential.issuer == "Amazon")
    ).scalar_one()
    assert cred.issue_date.isoformat() == "2026-10-01"
    test = db.execute(
        select(ExternalTestResult).where(ExternalTestResult.account_id == account.id)
    ).scalar_one()
    assert test.source == "coach" and test.scores == {"Strategic": 1}
    notes = db.execute(
        select(UserNote).where(UserNote.account_id == account.id).order_by(UserNote.created_at)
    ).scalars().all()
    assert [(n.job_id, n.source) for n in notes] == [(job.id, "coach"), (None, "coach")]


def test_placeholder_target_ids_stay_valid_uuids(db, account, monkeypatch):
    session = _session(db, account, "remember I hate commuting", "ok")
    _fake_model(monkeypatch, [{
        "intent": "add", "target": "user_notes", "target_id": "not-a-job",
        "value": {"text": "x"}, "source_message_index": 0, "rationale": "r",
    }])
    assert _extract_and_store(db, account, session) == []
    assert UUID(ZERO).int == 0
