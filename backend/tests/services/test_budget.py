"""Tests for the LLM spend circuit breaker in app.services.budget.

Two contracts under test after the 2026-05-29 "DB-authoritative budget" change:

1. `_load_config` reads the `platform_config` row directly. The DB value wins
   outright — there is no env-var fallback anymore, so a column of 0 means
   "no limit" even when the legacy LLM_*_BUDGET_CENTS env vars are set.
2. `check()` raises BudgetExceeded once the per-account (or global) 24h spend
   reaches the configured cap, and never raises when the cap is 0.

The DB session is a MagicMock; no real DB or network calls are made. The 60s
config cache is busted before each `_load_config` assertion so reads aren't
served stale from a previous test.
"""

from __future__ import annotations

from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.agents import BudgetExceeded
from app.services import budget


def _config_db(global_cents: int, account_cents: int) -> MagicMock:
    """A db stub whose `.get(PlatformConfig, 1)` returns a row with these caps."""
    row = MagicMock()
    row.global_daily_budget_cents = global_cents
    row.account_daily_budget_cents = account_cents
    db = MagicMock()
    db.get.return_value = row
    return db


def _spend_db(cents: int) -> MagicMock:
    """A db stub whose SUM query (`db.execute(...).scalar()`) returns `cents`."""
    db = MagicMock()
    db.execute.return_value = MagicMock(scalar=lambda: cents)
    return db


@pytest.fixture(autouse=True)
def _bust_cache(monkeypatch):
    """Each test starts and ends with a clean config cache. The paid allowance
    (0283) is off unless a test turns it on: the fake config rows here predate
    it."""
    budget.bust_cache()
    monkeypatch.setattr(budget, "_load_allowance", lambda db: 0)
    yield
    budget.bust_cache()


class TestLoadConfig:
    def test_returns_db_values(self) -> None:
        db = _config_db(global_cents=1000, account_cents=200)
        assert budget._load_config(db) == (1000, 200)

    def test_db_wins_over_legacy_env_vars(self, monkeypatch) -> None:
        # Legacy env vars are set high, but they must be ignored entirely now.
        monkeypatch.setenv("LLM_ACCOUNT_DAILY_BUDGET_CENTS", "99999")
        monkeypatch.setenv("LLM_PROFILE_DAILY_BUDGET_CENTS", "99999")
        monkeypatch.setenv("LLM_DAILY_BUDGET_CENTS", "99999")
        budget.bust_cache()

        db = _config_db(global_cents=0, account_cents=0)
        # 0 means unlimited — the env var must NOT leak back in.
        assert budget._load_config(db) == (0, 0)

    def test_no_row_means_unlimited(self) -> None:
        db = MagicMock()
        db.get.return_value = None
        assert budget._load_config(db) == (0, 0)


class TestCheck:
    def test_no_caps_returns_without_querying(self, monkeypatch) -> None:
        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 0))
        db = MagicMock()

        budget.check(db, account_id=uuid4())

        db.execute.assert_not_called()  # short-circuits before any SUM query

    def test_account_spend_over_cap_raises(self, monkeypatch) -> None:
        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 200))
        db = _spend_db(250)  # spent $2.50 against a $2.00 cap

        with pytest.raises(BudgetExceeded) as exc:
            budget.check(db, account_id=uuid4())
        assert exc.value.scope == "account"

    def test_account_spend_under_cap_passes(self, monkeypatch) -> None:
        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 200))
        db = _spend_db(150)  # $1.50 < $2.00

        budget.check(db, account_id=uuid4())  # no raise
        # Positive counterpart to test_no_caps_returns_without_querying: with a
        # cap set, the spend SUM query must actually run (not silently skipped).
        assert db.execute.called

    def test_account_spend_exactly_at_cap_raises(self, monkeypatch) -> None:
        # The guard is `spent >= cap`, so hitting the cap exactly trips it.
        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 200))
        db = _spend_db(200)

        with pytest.raises(BudgetExceeded):
            budget.check(db, account_id=uuid4())

    def test_global_cap_trips_independently(self, monkeypatch) -> None:
        # Account cap 0 (unlimited), global cap 1000, total spend over it.
        monkeypatch.setattr(budget, "_load_config", lambda _: (1000, 0))
        db = _spend_db(1200)

        with pytest.raises(BudgetExceeded) as exc:
            budget.check(db, account_id=uuid4())
        assert exc.value.scope == "global"


class TestFreeTierCap:
    """Migration 0282: free accounts use free_account_daily_budget_cents when set;
    NULL keeps today's single cap; paid and comp accounts always use the account cap."""

    @staticmethod
    def _db(*, plan: str, exempt: bool = False, free_cap: int | None, spent: int) -> MagicMock:
        from app.models.account import Account
        from app.models.platform import PlatformConfig

        acct = MagicMock(plan_tier=plan, billing_exempt=exempt, is_demo=False)
        row = MagicMock(free_account_daily_budget_cents=free_cap)
        db = MagicMock()
        db.get.side_effect = lambda model, _id: {Account: acct, PlatformConfig: row}[model]
        db.execute.return_value = MagicMock(scalar=lambda: spent)
        return db

    def test_free_account_uses_free_cap(self, monkeypatch) -> None:
        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 500))
        db = self._db(plan="free", free_cap=100, spent=120)
        assert budget.daily_cap_for(db, uuid4()) == 100
        with pytest.raises(BudgetExceeded):
            budget.check(db, account_id=uuid4())

    def test_unset_free_cap_follows_account_cap(self, monkeypatch) -> None:
        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 500))
        db = self._db(plan="free", free_cap=None, spent=120)
        assert budget.daily_cap_for(db, uuid4()) == 500
        budget.check(db, account_id=uuid4())  # $1.20 < $5: no raise

    def test_paid_account_ignores_free_cap(self, monkeypatch) -> None:
        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 500))
        db = self._db(plan="pro", free_cap=100, spent=120)
        assert budget.daily_cap_for(db, uuid4()) == 500

    def test_comp_account_on_free_plan_is_not_free(self, monkeypatch) -> None:
        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 500))
        db = self._db(plan="free", exempt=True, free_cap=100, spent=0)
        assert budget.daily_cap_for(db, uuid4()) == 500

    def test_free_cap_applies_even_when_paid_cap_is_unlimited(self, monkeypatch) -> None:
        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 0))
        db = self._db(plan="free", free_cap=100, spent=100)
        with pytest.raises(BudgetExceeded):
            budget.check(db, account_id=uuid4())


class TestDemoOnFreePlan:
    """A demo account is on the free plan: the free cap applies first, then the
    demo fence takes the lower of the two (#217 review)."""

    @staticmethod
    def _db(free_cap: int | None) -> MagicMock:
        from app.models.account import Account
        from app.models.platform import PlatformConfig

        acct = MagicMock(plan_tier="free", billing_exempt=False, is_demo=True)
        row = MagicMock(free_account_daily_budget_cents=free_cap)
        db = MagicMock()
        db.get.side_effect = lambda model, _id: {Account: acct, PlatformConfig: row}[model]
        return db

    def test_free_cap_below_demo_ceiling_wins(self, monkeypatch) -> None:
        from app.services.demo import DEMO_DAILY_BUDGET_CENTS

        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 1000))
        assert budget.daily_cap_for(self._db(100), uuid4()) == min(100, DEMO_DAILY_BUDGET_CENTS)

    def test_demo_ceiling_below_free_cap_wins(self, monkeypatch) -> None:
        from app.services.demo import DEMO_DAILY_BUDGET_CENTS

        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 1000))
        big = DEMO_DAILY_BUDGET_CENTS * 10
        assert budget.daily_cap_for(self._db(big), uuid4()) == DEMO_DAILY_BUDGET_CENTS

    def test_unlimited_free_cap_still_fenced_for_demo(self, monkeypatch) -> None:
        from app.services.demo import DEMO_DAILY_BUDGET_CENTS

        monkeypatch.setattr(budget, "_load_config", lambda _: (0, 1000))
        assert budget.daily_cap_for(self._db(0), uuid4()) == DEMO_DAILY_BUDGET_CENTS


class TestAllowancePeriod:
    """30-day periods from the subscription start (0283)."""

    @staticmethod
    def _acct(**kw):
        from types import SimpleNamespace

        return SimpleNamespace(**{"subscription_started_at": None, "created_at": None, **kw})

    def test_counts_from_subscription_start(self) -> None:
        from datetime import UTC, datetime, timedelta

        start = datetime(2026, 10, 1, 12, tzinfo=UTC)
        now = start + timedelta(days=45)
        s, e = budget.allowance_period(self._acct(subscription_started_at=start), now)
        assert (s, e) == (start + timedelta(days=30), start + timedelta(days=60))

    def test_boundary_belongs_to_the_new_period(self) -> None:
        from datetime import UTC, datetime, timedelta

        start = datetime(2026, 10, 1, tzinfo=UTC)
        s, _ = budget.allowance_period(
            self._acct(subscription_started_at=start), start + timedelta(days=30)
        )
        assert s == start + timedelta(days=30)

    def test_falls_back_to_created_at_and_handles_naive_dates(self) -> None:
        from datetime import UTC, datetime, timedelta

        created = datetime(2026, 11, 1)  # naive, as some rows load
        now = datetime(2026, 11, 10, tzinfo=UTC)
        s, e = budget.allowance_period(self._acct(created_at=created), now)
        assert s == created.replace(tzinfo=UTC) and e == s + timedelta(days=30)

    def test_future_anchor_starts_at_the_anchor(self) -> None:
        from datetime import UTC, datetime, timedelta

        now = datetime(2026, 11, 10, tzinfo=UTC)
        future = now + timedelta(hours=1)
        s, _ = budget.allowance_period(self._acct(subscription_started_at=future), now)
        assert s == future


def test_budget_exceeded_payload_has_no_amounts() -> None:
    e = BudgetExceeded(
        "allowance", "You've used this month's AI allowance.",
        renews_at="2027-01-01T00:00:00+00:00",
    )
    assert e.payload() == {
        "code": "budget_exceeded", "scope": "allowance",
        "renews_at": "2027-01-01T00:00:00+00:00",
        "message": "You've used this month's AI allowance.",
    }
