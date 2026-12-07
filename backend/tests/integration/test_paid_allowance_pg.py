"""Real-Postgres tests for migration 0283: the paid 30-day AI allowance, from
Admin -> Settings through enforcement, the Home notice and the Health counts.

Synthetic accounts and usage only. The platform_config row is restored after
each test.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.agents import BudgetExceeded
from app.api.accounts import _allowance_notice
from app.api.admin import PlatformConfigUpdate, update_settings
from app.db import SessionLocal
from app.models.account import Account
from app.models.platform import PlatformConfig
from app.models.usage import LLMUsage
from app.services import budget, ops_snapshot

pytestmark = pytest.mark.pg_integration

_FIELDS = (
    "global_daily_budget_cents", "account_daily_budget_cents",
    "free_account_daily_budget_cents", "global_monthly_budget_cents",
    "paid_monthly_allowance_cents",
)


@pytest.fixture()
def db():
    s = SessionLocal()
    row = s.get(PlatformConfig, 1)
    saved = {f: getattr(row, f) for f in _FIELDS}
    try:
        yield s
    finally:
        s.rollback()
        row = s.get(PlatformConfig, 1)
        for f, v in saved.items():
            setattr(row, f, v)
        s.commit()
        budget.bust_cache()
        s.close()


NOW = datetime.now(UTC)
# Subscribed 40 days ago: the current period started 10 days ago.
STARTED = NOW - timedelta(days=40)


@pytest.fixture()
def accounts(db):
    tag = uuid4().hex[:10]
    free = Account(email=f"allow-free-{tag}@example.test")
    paid = Account(email=f"allow-paid-{tag}@example.test", plan_tier="pro_monthly",
                   subscription_started_at=STARTED)
    comp = Account(email=f"allow-comp-{tag}@example.test", billing_exempt=True)
    db.add_all([free, paid, comp])
    db.commit()
    yield free, paid, comp
    for a in (free, paid, comp):
        db.execute(text("DELETE FROM llm_usage WHERE account_id = :id"), {"id": str(a.id)})
        db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


def _put(db, **kw):
    base = {"global_daily_budget_cents": 0, "account_daily_budget_cents": 0,
            "coach_max_chars_per_message": 4000, "coach_max_turns_per_session": 50}
    return update_settings(PlatformConfigUpdate(**{**base, **kw}), _=None, db=db)


def _spend(db, acct, cents: int, at: datetime) -> None:
    db.add(LLMUsage(account_id=acct.id, agent="coach", model="claude-test-allowance",
                    input_tokens=1, output_tokens=1, cost_cents=cents, latency_ms=1,
                    ok=True, created_at=at))
    db.commit()


def test_round_trip_and_omitted_is_unchanged(db) -> None:
    assert _put(db, paid_monthly_allowance_cents=1500).paid_monthly_allowance_cents == 1500
    assert _put(db).paid_monthly_allowance_cents == 1500
    assert _put(db, paid_monthly_allowance_cents=0).paid_monthly_allowance_cents == 0


def test_off_means_no_enforcement(db, accounts) -> None:
    _, paid, _ = accounts
    _put(db, paid_monthly_allowance_cents=0)
    _spend(db, paid, 5000, NOW - timedelta(hours=2))
    budget.check(db, paid.id)  # no daily cap, no allowance: nothing raises


def test_paid_account_stops_at_its_allowance_with_the_renewal_date(db, accounts) -> None:
    _, paid, _ = accounts
    _put(db, paid_monthly_allowance_cents=1500)
    _spend(db, paid, 1499, NOW - timedelta(days=2))
    budget.check(db, paid.id)

    _spend(db, paid, 1, NOW - timedelta(hours=1))
    with pytest.raises(BudgetExceeded) as exc:
        budget.check(db, paid.id)
    assert exc.value.scope == "allowance"
    renews = datetime.fromisoformat(exc.value.renews_at)
    assert abs(renews - (STARTED + timedelta(days=60))) < timedelta(seconds=1)
    payload = exc.value.payload()
    assert payload["code"] == "budget_exceeded" and payload["scope"] == "allowance"
    assert "$" not in payload["message"]


def test_spend_before_the_current_period_does_not_count(db, accounts) -> None:
    _, paid, _ = accounts
    _put(db, paid_monthly_allowance_cents=1500)
    _spend(db, paid, 5000, NOW - timedelta(days=15))  # previous period
    budget.check(db, paid.id)


def test_free_accounts_are_not_on_the_allowance(db, accounts) -> None:
    free, _, _ = accounts
    _put(db, paid_monthly_allowance_cents=1500, free_account_daily_budget_cents=0)
    _spend(db, free, 5000, NOW - timedelta(days=2))
    budget.check(db, free.id)


def test_comp_accounts_count_from_creation(db, accounts) -> None:
    _, _, comp = accounts
    _put(db, paid_monthly_allowance_cents=1500)
    # A comp account's first period starts at creation, so spend now.
    _spend(db, comp, 1500, datetime.now(UTC))
    with pytest.raises(BudgetExceeded) as exc:
        budget.check(db, comp.id)
    assert exc.value.scope == "allowance"


def test_home_notice_only_from_80_percent(db, accounts) -> None:
    _, paid, _ = accounts
    _put(db, paid_monthly_allowance_cents=1000)
    _spend(db, paid, 790, NOW - timedelta(days=1))
    assert _allowance_notice(db, paid, NOW) is None

    _spend(db, paid, 10, NOW - timedelta(hours=1))
    notice = _allowance_notice(db, paid, NOW)
    assert notice is not None and notice["reached"] is False
    assert set(notice) == {"reached", "renews_at"}  # no amounts, no percentage

    _spend(db, paid, 200, NOW - timedelta(minutes=5))
    assert _allowance_notice(db, paid, NOW)["reached"] is True


def test_health_counts_paid_accounts_near_or_at_the_allowance(db, accounts) -> None:
    _, paid, comp = accounts
    _put(db, paid_monthly_allowance_cents=1000)
    before = ops_snapshot.collect(db, now=NOW)
    _spend(db, paid, 850, NOW - timedelta(hours=3))
    now = datetime.now(UTC)
    _spend(db, comp, 1000, now)  # after the comp account's creation
    snap = ops_snapshot.collect(db, now=now + timedelta(seconds=1))
    assert snap["paid_allowance_cents"] == 1000
    assert snap["paid_allowance_running_low"] == before["paid_allowance_running_low"] + 1
    assert snap["paid_allowance_reached"] == before["paid_allowance_reached"] + 1


def test_admins_have_no_limits(db) -> None:
    """Owner decision 2026-12-07: admins are not metered by the free
    allowances, the daily limits or the paid allowance."""
    from app.services.quotas import is_free

    tag = uuid4().hex[:10]
    admin_free = Account(email=f"allow-admin-{tag}@example.test", is_admin=True)
    admin_paid = Account(email=f"allow-admin-paid-{tag}@example.test", is_admin=True,
                         plan_tier="pro_monthly", subscription_started_at=STARTED)
    db.add_all([admin_free, admin_paid])
    db.commit()
    try:
        _put(db, paid_monthly_allowance_cents=100, account_daily_budget_cents=100,
             free_account_daily_budget_cents=100)
        for a in (admin_free, admin_paid):
            _spend(db, a, 5000, datetime.now(UTC))
            assert is_free(a) is False
            assert budget.daily_cap_for(db, a.id) == 0
            assert budget.allowance_status(db, a) is None
            budget.check(db, a.id)  # nothing raises
    finally:
        for a in (admin_free, admin_paid):
            db.execute(text("DELETE FROM llm_usage WHERE account_id = :id"), {"id": str(a.id)})
            db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
        db.commit()


def test_health_counts_free_accounts_at_the_daily_limit(db) -> None:
    """Replaced the spend-anomaly detector (2026-12-07): a free account at
    its daily limit is counted; admins and spend under the limit are not."""
    tag = uuid4().hex[:10]
    hit = Account(email=f"allow-freehit-{tag}@example.test")
    under = Account(email=f"allow-freeunder-{tag}@example.test")
    admin = Account(email=f"allow-freeadmin-{tag}@example.test", is_admin=True)
    db.add_all([hit, under, admin])
    db.commit()
    try:
        _put(db, free_account_daily_budget_cents=100)
        before = ops_snapshot.collect(db)["free_at_daily_limit_24h"]
        now = datetime.now(UTC)
        _spend(db, hit, 100, now)
        _spend(db, under, 99, now)
        _spend(db, admin, 500, now)
        after = ops_snapshot.collect(db)["free_at_daily_limit_24h"]
        assert after - before == 1
    finally:
        for a in (hit, under, admin):
            db.execute(text("DELETE FROM llm_usage WHERE account_id = :id"), {"id": str(a.id)})
            db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
        db.commit()
