"""Real-Postgres tests for the MCP profile and pipeline writes (plan PR 14).

suggest_preference, add_achievement, add_credential, add_career_role,
update_job_status and record_job_outcome, driven over /mcp like a client.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

import app.api.career_base as career_base_api
from app.main import app
from app.models.account import Account
from app.models.achievement import Achievement
from app.models.background import Credential
from app.models.career_role import CareerRole
from app.models.job import Job, JobEvent
from app.models.profile_preference import ProfilePreference
from app.services import profile_preferences
from tests.integration.test_mcp_server_pg import _audit, _call, _job, _token, db  # noqa: F401

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def account(db):  # noqa: F811
    a = Account(email=f"mcp-w-{uuid4().hex[:10]}@example.test", mcp_access=True)
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def test_suggest_preference_lands_as_suggestion_and_reaches_no_prompt(db, account, client):  # noqa: F811
    raw = _token(db, account)
    out, err = _call(client, raw, "suggest_preference", text="Won't relocate outside Milan",
                     why="Said so when talking about the Zurich role.")
    assert err is None and out["saved_as"] == "preference_suggestion"
    assert "confirms" in out["where_it_landed"]
    db.expire_all()
    row = db.execute(
        select(ProfilePreference).where(ProfilePreference.account_id == account.id)
    ).scalar_one()
    assert (row.status, row.origin) == ("suggested", "mcp")
    assert profile_preferences.confirmed(db, account.id) == []

    again, _ = _call(client, raw, "suggest_preference", text="won't  relocate outside milan")
    assert again["saved_as"] == "preference_existing" and again["id"] == str(row.id)
    row.status = "dismissed"
    db.commit()
    third, _ = _call(client, raw, "suggest_preference", text="Won't relocate outside Milan")
    assert "dismissed" in third["where_it_landed"]


def test_add_achievement_and_credential(db, account, client):  # noqa: F811
    role = CareerRole(account_id=account.id, company="Acme", title="PM", summary="x",
                      summary_bullets=[])
    db.add(role)
    db.commit()
    raw = _token(db, account)
    out, err = _call(client, raw, "add_achievement", title="Cut churn by 12%",
                     context="Rebuilt onboarding", metric="12% lower churn in 6 months",
                     skills=["onboarding", "analytics"], role_id=str(role.id))
    assert err is None and out["saved_as"] == "achievement"
    assert "PM at Acme" in out["where_it_landed"]
    dup, _ = _call(client, raw, "add_achievement", title="cut churn by 12%")
    assert dup["saved_as"] == "achievement_existing"
    _, err = _call(client, raw, "add_achievement", title="X", role_id=str(uuid4()))
    assert "No role" in err
    db.expire_all()
    assert len(db.execute(
        select(Achievement).where(Achievement.account_id == account.id)
    ).scalars().all()) == 1

    out, err = _call(client, raw, "add_credential", name="PSM I", issuer="Scrum.org",
                     issue_date="2024-05-01")
    assert err is None and out["saved_as"] == "certification"
    _, err = _call(client, raw, "add_credential", name="Course", kind="degree")
    assert "certification or course" in err
    _, err = _call(client, raw, "add_credential", name="Future", issue_date="2999-01-01")
    assert "future" in err
    db.expire_all()
    cred = db.execute(select(Credential).where(Credential.account_id == account.id)).scalar_one()
    assert (cred.kind, cred.issuer) == ("certification", "Scrum.org")


def test_add_career_role_uses_the_app_path_and_dedups(db, account, client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        career_base_api, "restructure_role_summary", lambda prose, db=None, **kw: ["Led a team"]
    )
    monkeypatch.setattr(career_base_api, "_extract_achievements_for_role", lambda *a, **k: 0)
    raw = _token(db, account)
    args = dict(company="Brightledger", title="Payments PM", summary="Led the payments team.",
                start_date="2021-03-01")
    out, err = _call(client, raw, "add_career_role", **args)
    assert err is None and out["saved_as"] == "career_role"
    again, _ = _call(client, raw, "add_career_role", **args)
    assert again["saved_as"] == "role_existing" and again["id"] == out["id"]
    _, err = _call(client, raw, "add_career_role", company="A", title="B", summary="c",
                   start_date="2022-01-01", end_date="2021-01-01")
    assert "end_date" in err
    db.expire_all()
    role = db.execute(select(CareerRole).where(CareerRole.account_id == account.id)).scalar_one()
    assert role.summary_bullets == ["Led a team"]


def test_job_status_and_outcome(db, account, client):  # noqa: F811
    job = _job(db, account, status="applied")
    raw = _token(db, account)
    out, err = _call(client, raw, "update_job_status", job_id=str(job.id), status="interview")
    assert err is None and out["status"] == "interview"
    _, err = _call(client, raw, "update_job_status", job_id=str(job.id), status="ghosted")
    assert "Unknown status" in err

    out, err = _call(client, raw, "record_job_outcome", job_id=str(job.id),
                     reason="after_interview", note="They went with an internal hire.")
    assert err is None and out["status"] == "rejected"
    db.expire_all()
    j = db.get(Job, job.id)
    assert j.outcome_reason == "after_interview"
    assert j.outcome_note == "They went with an internal hire."
    events = db.execute(
        select(JobEvent.event_type).where(JobEvent.job_id == job.id)
    ).scalars().all()
    assert events.count("status_change") == 2

    _, err = _call(client, raw, "record_job_outcome", job_id=str(job.id), reason="after_cv",
                   pass_driver="fit")
    assert "pass_driver only applies" in err
    out, _ = _call(client, raw, "record_job_outcome", job_id=str(job.id), reason="declined")
    assert out["status"] == "offer"


def test_writes_are_scoped(db, account, client):  # noqa: F811
    other = Account(email=f"mcp-w-{uuid4().hex[:10]}@example.test", mcp_access=True)
    db.add(other)
    db.commit()
    try:
        job = _job(db, other)
        raw = _token(db, account)
        _, err = _call(client, raw, "update_job_status", job_id=str(job.id), status="applied")
        assert "No job" in err
        read_only = _token(db, account, scopes=["profile:read", "jobs:read"])
        _, err = _call(client, read_only, "suggest_preference", text="Remote only")
        assert "profile:write" in err
        _, err = _call(client, read_only, "record_job_outcome", job_id=str(job.id),
                       reason="passed")
        assert "jobs:write" in err
        assert ("suggest_preference", False, "scope") in _audit(db, account)
    finally:
        db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(other.id)})
        db.commit()
