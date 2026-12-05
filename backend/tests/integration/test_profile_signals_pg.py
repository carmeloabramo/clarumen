"""Real-Postgres tests for the cross-tab learning ledger (migration 0226).

Drives the real handlers (called as plain functions, so no auth plumbing) and
the recorder against Postgres: SAVEPOINT behaviour, the partial index and
JSONB reassignment are exactly what SQLite would paper over.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.api import accounts as accounts_api
from app.api import coach as coach_api
from app.api import jobs as jobs_api
from app.db import SessionLocal
from app.models.account import Account
from app.models.career_role import CareerRole
from app.models.coach_extraction import CoachExtractionProposal
from app.models.coach_session import CoachSession
from app.models.job import Job
from app.models.profile_signal import ProfileSignal
from app.services import profile_signals, retention

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def _make_account(db, *, consent: bool = True, learning: bool = True) -> Account:
    acct = Account(
        email=f"signals-it-{uuid4().hex[:10]}@example.test",
        coach_consent_at=datetime.now(UTC) if consent else None,
        profile_learning_enabled=learning,
    )
    db.add(acct)
    db.commit()
    return acct


@pytest.fixture()
def accounts(db):
    made: list = []

    def make(**kw) -> Account:
        a = _make_account(db, **kw)
        made.append(a.id)
        return a

    yield make
    db.rollback()
    for aid in made:
        db.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": str(aid)})
    db.commit()


def _signals(db, account_id, kind=None) -> list[ProfileSignal]:
    q = select(ProfileSignal).where(ProfileSignal.account_id == account_id)
    if kind:
        q = q.where(ProfileSignal.kind == kind)
    db.expire_all()
    return list(db.execute(q.order_by(ProfileSignal.created_at)).scalars())


def _job(db, account, **kw) -> Job:
    j = Job(account_id=account.id, title="Head of Product", company="Acme", **kw)
    db.add(j)
    db.commit()
    return j


# --- gating -------------------------------------------------------------------


@pytest.mark.parametrize(("consent", "learning"), [(False, True), (True, False)])
def test_nothing_is_recorded_without_consent_and_switch(db, accounts, consent, learning):
    a = accounts(consent=consent, learning=learning)
    j = _job(db, a, status="rejected")
    jobs_api.set_outcome(
        j.id, jobs_api.OutcomeUpdate(outcome_reason="no_reply"), aid=a.id, db=db
    )
    assert _signals(db, a.id) == []


def test_unknown_kind_is_a_programming_error(db, accounts):
    a = accounts()
    with pytest.raises(ValueError):
        profile_signals.record(db, a.id, source="x", kind="bogus", payload={})


def test_a_failed_write_does_not_poison_the_request(db, accounts, monkeypatch):
    a = accounts()
    j = _job(db, a, status="rejected")

    def boom(*args, **kwargs):
        raise RuntimeError("ledger down")

    monkeypatch.setattr(profile_signals, "_pending", boom)
    out = jobs_api.set_outcome(
        j.id, jobs_api.OutcomeUpdate(outcome_reason="no_reply"), aid=a.id, db=db
    )
    assert out.outcome_reason == "no_reply"
    db.expire_all()
    assert db.get(Job, j.id).outcome_reason == "no_reply"


# --- job outcomes -------------------------------------------------------------


def test_outcome_is_recorded_and_re_edits_replace_it(db, accounts):
    a = accounts()
    j = _job(db, a, status="applied", fit_score=7, tier="B")
    jobs_api.update_status(
        j.id,
        jobs_api.StatusUpdate(
            status="rejected", outcome_reason="passed", pass_driver="location",
            outcome_note="Five days in office",
        ),
        aid=a.id,
        db=db,
    )
    [sig] = _signals(db, a.id, "job_outcome")
    assert sig.source == "jobs" and sig.source_id == j.id
    assert sig.payload["reason"] == "passed"
    assert sig.payload["pass_driver"] == "location"
    assert sig.payload["from_status"] == "applied"
    assert sig.payload["note"] == "Five days in office"
    assert sig.payload["fit_score"] == 7

    jobs_api.set_outcome(
        j.id, jobs_api.OutcomeUpdate(outcome_reason="withdrew"), aid=a.id, db=db
    )
    [sig] = _signals(db, a.id, "job_outcome")
    assert sig.payload["reason"] == "withdrew"


def test_status_move_without_reason_records_nothing(db, accounts):
    a = accounts()
    j = _job(db, a, status="to_assess")
    jobs_api.update_status(j.id, jobs_api.StatusUpdate(status="applied"), aid=a.id, db=db)
    assert _signals(db, a.id) == []


# --- document edits -----------------------------------------------------------


def test_cv_edits_coalesce_into_one_before_after_pair(db, accounts):
    a = accounts()
    j = _job(db, a, tailored_cv_md="# CV\nSummary line\n- Led a team of 8")
    for md in (
        "# CV\n- Led a team of 8",
        "# CV\n- Led a team of 8 engineers",
    ):
        jobs_api.update_tailored_cv(
            j.id, jobs_api.TailoredCVUpdate(markdown=md), aid=a.id, db=db
        )
    [sig] = _signals(db, a.id, "tailored_cv_edited")
    assert sig.payload["before"] == "# CV\nSummary line\n- Led a team of 8"
    assert sig.payload["after"] == "# CV\n- Led a team of 8 engineers"
    assert sig.payload["title"] == "Head of Product"


def test_unchanged_save_records_nothing(db, accounts):
    a = accounts()
    j = _job(db, a, cover_letter_md="Dear team")
    jobs_api.update_cover_letter(
        j.id, jobs_api.CoverLetterUpdate(markdown="Dear team"), aid=a.id, db=db
    )
    assert _signals(db, a.id) == []


def test_ai_regeneration_seals_the_pair_and_the_next_edit_starts_fresh(db, accounts):
    a = accounts()
    j = _job(db, a, cover_letter_md="v1 by AI")
    jobs_api.update_cover_letter(
        j.id, jobs_api.CoverLetterUpdate(markdown="v1 edited"), aid=a.id, db=db
    )
    # What gen_cover_letter does just before it overwrites the text.
    profile_signals.seal_pending_edit(db, a.id, kind="cover_letter_edited", source_id=j.id)
    j = db.get(Job, j.id)
    j.cover_letter_md = "v2 by AI"
    db.commit()
    jobs_api.update_cover_letter(
        j.id, jobs_api.CoverLetterUpdate(markdown="v2 edited"), aid=a.id, db=db
    )
    first, second = _signals(db, a.id, "cover_letter_edited")
    assert (first.payload["before"], first.payload["after"]) == ("v1 by AI", "v1 edited")
    assert first.payload["sealed"] is True
    assert (second.payload["before"], second.payload["after"]) == ("v2 by AI", "v2 edited")


# --- coach suggestions --------------------------------------------------------


def test_dismissed_suggestion_is_recorded(db, accounts):
    a = accounts()
    role = CareerRole(account_id=a.id, title="PM", company="Acme")
    sess = CoachSession(account_id=a.id, context="coach", messages=[])
    db.add_all([role, sess])
    db.flush()
    p = CoachExtractionProposal(
        account_id=a.id,
        coach_session_id=sess.id,
        target_table="career_roles",
        target_id=role.id,
        field="summary_bullets",
        intent="add",
        proposed_value="Shipped the billing rewrite",
        rationale="Mentioned in session",
    )
    db.add(p)
    db.commit()
    coach_api.reject_proposal(p.id, aid=a.id, db=db)
    [sig] = _signals(db, a.id, "proposal_dismissed")
    assert sig.source_id == p.id
    assert sig.payload["proposed"] == "Shipped the billing rewrite"
    assert sig.payload["target"] == "career_roles"


# --- the switch, retention, export --------------------------------------------


def test_switching_learning_off_deletes_pending_signals_only(db, accounts):
    a = accounts()
    profile_signals.record(
        db, a.id, source="jobs", kind="job_outcome", payload={"reason": "no_reply"}
    )
    profile_signals.record(
        db, a.id, source="jobs", kind="job_outcome", payload={"reason": "after_cv"}
    )
    db.commit()
    consumed = _signals(db, a.id)[0]
    consumed.consumed_at = datetime.now(UTC)
    db.commit()

    out = accounts_api.update_me(
        accounts_api.AccountUpdate(profile_learning=False), aid=a.id, db=db
    )
    assert out.profile_learning is False
    left = _signals(db, a.id)
    assert [s.id for s in left] == [consumed.id]

    # And nothing new lands while it is off.
    j = _job(db, a, status="rejected")
    jobs_api.set_outcome(
        j.id, jobs_api.OutcomeUpdate(outcome_reason="no_reply"), aid=a.id, db=db
    )
    assert len(_signals(db, a.id)) == 1


def test_retention_drops_signals_after_90_days(db, accounts):
    a = accounts()
    profile_signals.record(db, a.id, source="jobs", kind="job_outcome", payload={})
    profile_signals.record(db, a.id, source="jobs", kind="job_outcome", payload={})
    db.commit()
    old, fresh = _signals(db, a.id)
    old.created_at = datetime.now(UTC) - timedelta(days=91)
    db.commit()
    counts = retention.sweep(db)
    assert counts["profile_signals_deleted"] >= 1
    assert [s.id for s in _signals(db, a.id)] == [fresh.id]


def test_account_deletion_cascades(db, accounts):
    aid = accounts().id
    profile_signals.record(db, aid, source="jobs", kind="job_outcome", payload={})
    db.commit()
    assert len(_signals(db, aid)) == 1
    db.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": str(aid)})
    db.commit()
    assert _signals(db, aid) == []


def test_assessment_records_blocker_and_soft_gaps_only(db, accounts):
    from app.schemas.assessment import Assessment
    from app.services import assessment_runner

    a = accounts()
    j = _job(db, a, fit_score=5, tier="C")
    parsed = Assessment.model_validate(
        {
            "overall": {
                "fit_score": 5, "tier": "C", "apply_recommendation": "stretch",
                "rationale": "r",
            },
            "energy_alignment": "medium",
            "gaps": [
                {"requirement": "German C1", "severity": "blocker",
                 "what_is_missing": "No German", "mitigation": "m"},
                {"requirement": "Fintech", "severity": "soft",
                 "what_is_missing": "No fintech", "mitigation": "m"},
                {"requirement": "SQL", "severity": "nice_to_have",
                 "what_is_missing": "-", "mitigation": "m"},
            ],
        }
    )
    assessment_runner._record_gap_signal(db, a.id, j, parsed)
    db.commit()
    [sig] = _signals(db, a.id, "assessment_gaps")
    assert [g["requirement"] for g in sig.payload["gaps"]] == ["German C1", "Fintech"]
    assert sig.source == "assessment" and sig.source_id == j.id
