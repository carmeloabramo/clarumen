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
def _bust_cache():
    """Each test starts and ends with a clean config cache."""
    budget.bust_cache()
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
