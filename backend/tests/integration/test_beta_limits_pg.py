"""Real-Postgres tests for the beta free-tier controls (migration 0209).

- `platform_config.free_limits` overrides the code defaults in reserve_quota,
  and ignores junk values;
- the "would you pay?" survey stores an answer and the admin summary counts it.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.deps import current_account_id, require_admin
from app.db import SessionLocal
from app.main import app
from app.models.account import Account
from app.models.pay_survey import PaySurveyResponse
from app.models.platform import PlatformConfig
from app.services import quotas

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
    a = Account(email=f"beta-{uuid4().hex[:10]}@example.com")
    db.add(a)
    db.commit()
    yield a
    db.delete(db.get(Account, a.id))
    db.commit()


@pytest.fixture()
def restore_limits(db):
    before = db.get(PlatformConfig, 1).free_limits
    yield
    cfg = db.get(PlatformConfig, 1)
    cfg.free_limits = before
    db.commit()


def test_override_raises_and_lowers_limits(db, account, restore_limits) -> None:
    cfg = db.get(PlatformConfig, 1)
    cfg.free_limits = {"apps": 2, "jobs": "lots", "bogus": 9, "cv_uploads": -1}
    db.commit()

    limits = quotas.free_limits(db)
    assert limits["apps"] == 2
    assert limits["jobs"] == quotas._FREE_LIMITS["jobs"]  # junk ignored
    assert limits["cv_uploads"] == quotas._FREE_LIMITS["cv_uploads"]
    assert "bogus" not in limits

    acct = db.get(Account, account.id)
    quotas.reserve_quota(db, acct.id, "apps", account=acct)
    quotas.reserve_quota(db, acct.id, "apps", account=acct)  # 2nd allowed now
    with pytest.raises(quotas.QuotaExceeded) as e:
        quotas.reserve_quota(db, acct.id, "apps", account=acct)
    assert e.value.limit == 2
    db.rollback()


def test_pay_survey_round_trip(db, account) -> None:
    app.dependency_overrides[current_account_id] = lambda: account.id
    app.dependency_overrides[require_admin] = lambda: account.id
    try:
        c = TestClient(app)
        r = c.post(
            "/api/feedback/pay-survey",
            json={"answer": "yes", "trigger_kind": "apps", "price_eur_month": 15,
                  "comment": "  worth it  ", "wants_job_matches": "yes"},
        )
        assert r.status_code == 201, r.text
        r = c.post("/api/feedback/pay-survey", json={"answer": "no", "price_eur_month": 5})
        assert r.status_code == 201
        assert c.post("/api/feedback/pay-survey", json={"answer": "sure"}).status_code == 422
        assert c.post(
            "/api/feedback/pay-survey", json={"answer": "yes", "wants_job_matches": "sure"}
        ).status_code == 422

        summary = c.get("/api/admin/pay-survey").json()
        mine = [x for x in summary["responses"] if x["account_email"] == account.email]
        assert {x["answer"] for x in mine} == {"yes", "no"}
        no = next(x for x in mine if x["answer"] == "no")
        assert no["price_eur_month"] is None  # a price only counts with yes/maybe
        yes = next(x for x in mine if x["answer"] == "yes")
        assert yes["comment"] == "worth it"
        assert yes["wants_job_matches"] == "yes"
        assert no["wants_job_matches"] is None  # optional, not answered
        assert summary["job_matches"]["yes"] >= 1
        assert summary["yes"] >= 1 and summary["no"] >= 1
    finally:
        app.dependency_overrides.pop(current_account_id, None)
        app.dependency_overrides.pop(require_admin, None)
        db.query(PaySurveyResponse).filter(
            PaySurveyResponse.account_id == account.id
        ).delete()
        db.commit()
