"""Real-Postgres test for the coach's free first compose (PR 15b, 0253).

coach_synthesis v7 no longer writes CVs: save-to-library leaves each coach
slot empty with ``composed_at`` NULL, and the client then calls
POST /strategy/master-cvs/{slot}/compose. Compose is a paid feature, so the
first compose of a coach-configured slot is the one exception (it replaces
the CV the coach session used to write for free). These tests pin the
exception's edges: free accounts get exactly that first compose, keep the
coach provenance on it, and pay for everything after.
"""
from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import text

import app.api.strategy as strategy_api
from app.db import SessionLocal
from app.models.account import Account
from app.models.strategy import MasterCV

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
    a = Account(email=f"coach-compose-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


@pytest.fixture()
def fake_compose(monkeypatch):
    calls: list[str] = []

    def _compose(db, aid, **kw):
        calls.append(kw.get("target_audience") or "")
        return "# Composed CV"

    monkeypatch.setattr(strategy_api.cv_composer_agent, "compose_master_cv", _compose)
    monkeypatch.setattr(strategy_api.rate_limit, "check", lambda aid: None)
    return calls


def _slot(db, account, *, config_source, content_md="", composed_at=None) -> MasterCV:
    row = db.query(MasterCV).filter_by(account_id=account.id, variant="slot_1").one_or_none()
    if row is None:
        row = MasterCV(account_id=account.id, variant="slot_1")
        db.add(row)
    row.role_ids = []
    row.achievement_ids_by_role = {}
    row.target_audience = "Head of AI at an AI-native scale-up"
    row.config_source = config_source
    row.content_md = content_md
    row.composed_at = composed_at
    db.commit()
    return row


def _compose(db, account):
    return strategy_api.compose_master_cv(
        "slot_1", aid=account.id, _sub=account.id, account=account, db=db
    )


def test_free_account_gets_the_coach_first_compose(db, account, fake_compose) -> None:
    assert account.plan_tier == "free" and not account.billing_exempt
    _slot(db, account, config_source="coach")
    out = _compose(db, account)
    assert out.content_md == "# Composed CV"
    assert out.composed_at is not None
    # The coach's own first compose keeps the "built by your coach" provenance.
    assert out.config_source == "coach"
    assert fake_compose == ["Head of AI at an AI-native scale-up"]


def test_fallback_config_counts_as_coach(db, account, fake_compose) -> None:
    _slot(db, account, config_source="coach_fallback")
    assert _compose(db, account).config_source == "coach_fallback"


def test_free_recompose_after_first_compose_is_paid(db, account, fake_compose) -> None:
    _slot(db, account, config_source="coach")
    _compose(db, account)
    with pytest.raises(HTTPException) as exc:
        _compose(db, account)
    assert exc.value.status_code == 402
    assert len(fake_compose) == 1


def test_blanking_content_does_not_reopen_the_free_compose(db, account, fake_compose) -> None:
    """composed_at stays set once composed, so emptying the CV text (PUT keeps
    config_source on a content-only edit) is not a free-compose loop."""
    _slot(db, account, config_source="coach", content_md="", composed_at=datetime.now(UTC))
    with pytest.raises(HTTPException) as exc:
        _compose(db, account)
    assert exc.value.status_code == 402


def test_manual_slot_stays_paid(db, account, fake_compose) -> None:
    _slot(db, account, config_source=None)
    with pytest.raises(HTTPException) as exc:
        _compose(db, account)
    assert exc.value.status_code == 402
    assert fake_compose == []


def test_paid_account_recompose_clears_coach_provenance(db, account, fake_compose) -> None:
    account.plan_tier = "pro_monthly"
    db.commit()
    _slot(db, account, config_source="coach", content_md="# Old", composed_at=datetime.now(UTC))
    out = _compose(db, account)
    assert out.config_source is None
