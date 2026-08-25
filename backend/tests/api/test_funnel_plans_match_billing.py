"""The funnel's plan vocabulary must match the plans billing actually sells.

Found 2026-08-25: `funnel.UpgradePlan` listed retired `pro_annual` and omitted
`pro_quarterly`, while `Billing.tsx` posts `pro_quarterly` to
`/funnel/upgrade-click`. The POST is fire-and-forget (`.catch(() => {})`), so
every 3-month-pass upgrade click 422'd and vanished — zero funnel data on one of
two sold plans, with nothing surfacing the loss.

Static rather than behavioural, deliberately: the failure mode is two literals
drifting apart, and comparing the literals is what catches that. A request-level
test would only prove whichever value the test itself chose to send.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

from app.api.funnel import UpgradePlan

_BILLING_API = Path(__file__).resolve().parents[2] / "app" / "api" / "billing.py"


def _plans_sold() -> set[str]:
    """Pull the plan alternation out of CheckoutBody's regex pattern."""
    source = _BILLING_API.read_text(encoding="utf-8")
    match = re.search(r'plan:\s*str\s*=\s*Field\(\.\.\.,\s*pattern="\^\(([^)]+)\)\$"', source)
    assert match, "CheckoutBody.plan pattern not found — did the field change shape?"
    return set(match.group(1).split("|"))


def test_funnel_plan_vocabulary_matches_the_plans_billing_sells() -> None:
    assert set(get_args(UpgradePlan)) == _plans_sold()


def test_retired_pro_annual_is_in_neither() -> None:
    # It is still a valid `plan_tier` for anyone grandfathered in, but it is not
    # purchasable, so it must not be an upgrade-click value either.
    assert "pro_annual" not in get_args(UpgradePlan)
    assert "pro_annual" not in _plans_sold()


def test_the_three_month_pass_is_trackable() -> None:
    # The specific regression: this is the plan whose clicks were being dropped.
    assert "pro_quarterly" in get_args(UpgradePlan)
