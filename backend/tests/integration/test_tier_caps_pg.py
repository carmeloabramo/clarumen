"""Real-Postgres tests for migration 0282: the free-tier daily cap and the
monthly spend line, through Admin -> Settings and into budget enforcement.

Synthetic accounts only. The platform_config row is restored after each test.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.api.admin import PlatformConfigUpdate, update_settings
from app.db import SessionLocal
from app.models.account import Account
from app.models.platform import PlatformConfig
from app.services import budget

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    row = s.get(PlatformConfig, 1)
    saved = (
        row.global_daily_budget_cents, row.account_daily_budget_cents,
        row.free_account_daily_budget_cents, row.global_monthly_budget_cents,
    )
    try:
        yield s
    finally:
        s.rollback()
        row = s.get(PlatformConfig, 1)
        (row.global_daily_budget_cents, row.account_daily_budget_cents,
         row.free_account_daily_budget_cents, row.global_monthly_budget_cents) = saved
        s.commit()
        budget.bust_cache()
        s.close()


@pytest.fixture()
def accounts(db):
    free = Account(email=f"tier-free-{uuid4().hex[:10]}@example.test")
    paid = Account(email=f"tier-paid-{uuid4().hex[:10]}@example.test", plan_tier="pro_monthly")
    db.add_all([free, paid])
    db.commit()
    yield free, paid
    for a in (free, paid):
        db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


def _put(db, **kw):
    base = {"global_daily_budget_cents": 0, "account_daily_budget_cents": 500,
            "coach_max_chars_per_message": 4000, "coach_max_turns_per_session": 50}
    return update_settings(PlatformConfigUpdate(**{**base, **kw}), _=None, db=db)


def test_free_cap_is_set_after_0283(db) -> None:
    # 0282 left the free cap NULL ("follow the account cap"); 0283 sets an
    # unset cap to $1 so it no longer follows a cleared paid cap to "no limit".
    out = _put(db)
    assert out.free_account_daily_budget_cents is not None
    assert out.global_monthly_budget_cents >= 0


def test_free_cap_round_trip_and_enforcement(db, accounts) -> None:
    free, paid = accounts
    out = _put(db, free_account_daily_budget_cents=100, global_monthly_budget_cents=15000)
    assert out.free_account_daily_budget_cents == 100
    assert out.global_monthly_budget_cents == 15000
    assert budget.daily_cap_for(db, free.id) == 100
    assert budget.daily_cap_for(db, paid.id) == 500

    # Omitted = unchanged.
    out = _put(db)
    assert out.free_account_daily_budget_cents == 100
    assert out.global_monthly_budget_cents == 15000

    # Explicit null = follow the account cap again.
    out = _put(db, free_account_daily_budget_cents=None)
    assert out.free_account_daily_budget_cents is None
    assert budget.daily_cap_for(db, free.id) == 500
