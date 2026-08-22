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
    for attr in ("monthly_jobs_added", "monthly_apps_used",
                 "monthly_coach_sessions", "monthly_cv_uploads"):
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
        assert "pro_monthly" in src and "pro_annual" in src
