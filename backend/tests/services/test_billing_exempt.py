"""Tests for `billing_exempt` — comp access that survives Stripe.

Comp access (full entitlements, never billed) was previously faked by setting
`plan_tier = 'pro_monthly'`. That breaks the moment Stripe ships, because the
billing plan makes the webhook the only writer of `plan_tier` and a comp account
has no subscription to reconcile against — the first reconciliation resets it to
`free`, silently, at renewal time rather than deploy time.

Migration 0196 makes it a third orthogonal field. These tests pin the two
properties that make that safe: the exemption is honoured everywhere, and it is
honoured from ONE place, so a gate added later cannot forget it.
"""

from __future__ import annotations

import math

import pytest

from app.models.account import Account
from app.services.quotas import _FREE_LIMITS, is_free, monthly_quota


def _account(*, plan_tier: str = "free", exempt: bool = False) -> Account:
    a = Account(email="x@example.com", plan_tier=plan_tier)
    a.billing_exempt = exempt
    for attr in ("lifetime_jobs_added", "lifetime_apps_used",
                 "lifetime_coach_sessions", "lifetime_cv_uploads"):
        setattr(a, attr, 0)
    return a


class TestIsFreeIsTheChokePoint:
    """Every quota check and every tier gate routes through `is_free`. The
    exemption is applied there and nowhere else, deliberately — per-endpoint
    checks are how this kind of flag drifts out of sync."""

    def test_a_free_account_is_free(self) -> None:
        assert is_free(_account()) is True

    def test_an_exempt_account_is_not_free(self) -> None:
        """Not 'free' — it has full entitlements and simply never pays for them.
        Getting this backwards would meter the founder's own account."""
        assert is_free(_account(exempt=True)) is False

    def test_exemption_beats_a_free_tier(self) -> None:
        """The flag must win over `plan_tier`, since a comp account's tier is
        `free` by design after migration 0196 — that is the whole point."""
        a = _account(plan_tier="free", exempt=True)
        assert is_free(a) is False

    @pytest.mark.parametrize("kind", sorted(_FREE_LIMITS))
    def test_every_quota_kind_is_unlimited_when_exempt(self, kind: str) -> None:
        """Parametrised over `_FREE_LIMITS` rather than a hardcoded list, so a
        quota kind added later is covered without anyone remembering to."""
        _, limit = monthly_quota(_account(exempt=True), kind)  # type: ignore[arg-type]
        assert limit == math.inf

    @pytest.mark.parametrize("kind", sorted(_FREE_LIMITS))
    def test_every_quota_kind_is_limited_when_free(self, kind: str) -> None:
        """The inverse — proves the exemption is doing the work, not that the
        limits were never applied in the first place."""
        _, limit = monthly_quota(_account(), kind)  # type: ignore[arg-type]
        assert limit == _FREE_LIMITS[kind]


class TestRequirePaidGate:
    """`require_plan` had zero call sites until 2026-08-22. It is now wired at
    the eight endpoints docs/14-pricing.md always listed as paid, so its
    behaviour matters for the first time."""

    def test_exempt_accounts_pass_a_tier_gate_they_would_otherwise_fail(self) -> None:
        """A comp account has `plan_tier='free'`, so without the exemption check
        in `require_plan` it would be locked out of every paid feature — which
        is exactly what a naive backfill fix would have done to the founder."""
        from app.api.deps import require_plan

        dep = require_plan("pro_monthly", "pro_annual")
        exempt = _account(exempt=True)
        assert dep(account=exempt) is exempt

    def test_a_plain_free_account_is_refused(self) -> None:
        from fastapi import HTTPException

        from app.api.deps import require_plan

        dep = require_plan("pro_monthly", "pro_annual")
        with pytest.raises(HTTPException) as exc:
            dep(account=_account())
        assert exc.value.status_code == 402

    def test_require_paid_names_both_paid_tiers(self) -> None:
        """Annual must not be locked out of features monthly can reach — an easy
        omission, and one no user would report politely."""
        import inspect

        from app.api import deps

        src = inspect.getsource(deps.require_paid)
        assert "PAID_TIERS" in src
        assert "pro_monthly" in deps.PAID_TIERS and "pro_annual" in deps.PAID_TIERS


class TestExemptAccountsAreNotMetered:
    """The bypass that shipped in #91 and was caught by the owner.

    `reserve_quota` took `plan_tier: str` and compared it to `"free"` directly,
    never consulting `is_free`. A comp account sits at `plan_tier='free'` **by
    design** — the exemption carries the entitlement — so it passed every
    FEATURE gate (those route through `require_plan`) while still being METERED
    at free limits. Full access to paid features, capped at 10 job adds a month.

    The fix was structural rather than a second check: the function now takes
    the account row, so the bypass is unrepresentable instead of merely
    discouraged.
    """

    def test_reserve_quota_takes_the_account_not_a_tier_string(self) -> None:
        """Pins the signature itself. Reverting to a bare `plan_tier: str`
        reintroduces the bug in a way no behavioural test would catch, because
        the caller would simply pass the wrong thing again."""
        import inspect

        from app.services.quotas import reserve_quota

        params = inspect.signature(reserve_quota).parameters
        assert "account" in params, "reserve_quota must take the account row"
        assert "plan_tier" not in params, (
            "a bare tier string cannot express billing_exempt — that was the bug"
        )

    def test_reserve_quota_resolves_entitlement_through_is_free(self) -> None:
        import inspect

        from app.services import quotas

        src = inspect.getsource(quotas.reserve_quota)
        assert "is_free(account)" in src
        assert 'plan_tier == "free"' not in src, "direct comparison bypasses the exemption"

    def test_an_exempt_account_gets_no_limit(self) -> None:
        """The behaviour that matters: limit is None (unmetered), not the free
        ceiling, even though plan_tier is literally 'free'."""
        import math

        a = _account(plan_tier="free", exempt=True)
        for kind in _FREE_LIMITS:
            _, limit = monthly_quota(a, kind)  # type: ignore[arg-type]
            assert limit == math.inf, f"{kind} would still be metered for a comp account"
