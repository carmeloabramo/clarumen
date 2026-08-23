"""Tests for app.services.billing — the Stripe entitlement path.

No network. Stripe objects are plain dicts here, which is what the SDK hands the
handlers anyway after `construct_event`.

The properties worth pinning are the ones whose failure is silent: an event
applied twice, a comp account quietly re-tiered by a webhook, a dunning event
mistaken for a downgrade, or a tier resolved from metadata we wrote rather than
from the price the customer was actually charged.
"""

from __future__ import annotations

import pytest

from app.models.account import Account
from app.services import billing


def _account(**kw) -> Account:
    a = Account(email=kw.pop("email", "x@example.com"), plan_tier=kw.pop("plan_tier", "free"))
    a.billing_exempt = kw.pop("billing_exempt", False)
    a.subscription_status = kw.pop("subscription_status", "active")
    a.stripe_customer_id = kw.pop("stripe_customer_id", "cus_123")
    a.stripe_subscription_id = None
    a.interface_language = "en"
    for k, v in kw.items():
        setattr(a, k, v)
    return a


def _sub_event(etype: str, *, price: str, customer: str = "cus_123", eid: str = "evt_1") -> dict:
    return {
        "id": eid,
        "type": etype,
        "data": {
            "object": {
                "id": "sub_123",
                "customer": customer,
                "items": {"data": [{"price": {"id": price}}]},
            }
        },
    }


class TestTierResolution:
    """The tier comes from the PRICE, never from metadata we set ourselves."""

    def test_price_maps_to_tier(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "price_m")
        monkeypatch.setattr(billing.settings, "stripe_price_pro_quarterly", "price_q")
        sub = {"items": {"data": [{"price": {"id": "price_q"}}]}}
        assert billing._tier_from_subscription(sub) == "pro_quarterly"

    def test_unknown_price_resolves_to_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A price we do not recognise must NOT fall through to a default tier.
        Guessing here would grant entitlements for a product we did not sell."""
        monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "price_m")
        monkeypatch.setattr(billing.settings, "stripe_price_pro_quarterly", "price_q")
        sub = {"items": {"data": [{"price": {"id": "price_someone_elses"}}]}}
        assert billing._tier_from_subscription(sub) is None

    def test_the_quarterly_to_monthly_rollover_needs_no_special_handling(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """When the pass's schedule moves to its monthly phase, the price
        changes and Stripe sends subscription.updated. Because the tier is read
        from the price, the entitlement follows on its own — no scheduled job,
        no expiry column, no second code path."""
        monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "price_m")
        monkeypatch.setattr(billing.settings, "stripe_price_pro_quarterly", "price_q")
        assert billing._tier_from_subscription(
            {"items": {"data": [{"price": {"id": "price_q"}}]}}
        ) == "pro_quarterly"
        assert billing._tier_from_subscription(
            {"items": {"data": [{"price": {"id": "price_m"}}]}}
        ) == "pro_monthly"


class TestSetTier:
    def test_writes_the_tier_and_audits_it(self) -> None:
        added: list = []
        db = type("DB", (), {"add": lambda self, o: added.append(o)})()
        a = _account(plan_tier="free")

        billing.set_tier(db, a, "pro_monthly", event_id="evt_9")

        assert a.plan_tier == "pro_monthly"
        assert len(added) == 1
        ev = added[0]
        assert ev.event_type == "plan_tier_changed"
        assert ev.meta["from"] == "free" and ev.meta["to"] == "pro_monthly"
        assert ev.meta["by"] == "stripe", "the audit must say Stripe did this, not an admin"
        assert ev.meta["stripe_event_id"] == "evt_9"

    def test_a_no_op_change_is_not_audited(self) -> None:
        """Stripe re-sends subscription.updated for changes we do not care about
        (card updated, metadata edited). Auditing those would bury the real
        entitlement changes in noise."""
        added: list = []
        db = type("DB", (), {"add": lambda self, o: added.append(o)})()
        a = _account(plan_tier="pro_monthly")

        billing.set_tier(db, a, "pro_monthly", event_id="evt_9")
        assert added == []

    def test_never_touches_billing_exempt(self) -> None:
        """A comp account should never reach here — it has no Stripe customer —
        but if one ever did, the exemption must survive. It is the flag that
        keeps the founder's own accounts working, and Stripe must not own it."""
        db = type("DB", (), {"add": lambda self, o: None})()
        a = _account(plan_tier="free", billing_exempt=True)

        billing.set_tier(db, a, "pro_monthly", event_id="evt_9")
        assert a.billing_exempt is True


class TestApplyEvent:
    def test_payment_failure_suspends_but_does_not_downgrade(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Standing and entitlement are orthogonal. Dunning is a suspension, and
        `require_good_standing` already gates 21 endpoints on it — downgrading
        the tier as well would take away something the customer still paid for."""
        a = _account(plan_tier="pro_monthly")
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: a)
        monkeypatch.setattr(
            billing, "mailer", None, raising=False
        )

        db = type("DB", (), {"add": lambda self, o: None})()
        billing.apply_event(db, {
            "id": "evt_f", "type": "invoice.payment_failed",
            "data": {"object": {"customer": "cus_123"}},
        })

        assert a.subscription_status == "inactive"
        assert a.plan_tier == "pro_monthly", "dunning must not downgrade the tier"

    def test_subscription_deleted_downgrades_to_free(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        a = _account(plan_tier="pro_monthly", stripe_subscription_id="sub_123")
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: a)
        db = type("DB", (), {"add": lambda self, o: None})()

        billing.apply_event(db, {
            "id": "evt_d", "type": "customer.subscription.deleted",
            "data": {"object": {"customer": "cus_123"}},
        })

        assert a.plan_tier == "free"
        assert a.stripe_subscription_id is None, "a dead subscription id must not linger"

    def test_an_unrecognised_price_changes_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "price_m")
        monkeypatch.setattr(billing.settings, "stripe_price_pro_quarterly", "price_q")
        a = _account(plan_tier="free")
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: a)
        db = type("DB", (), {"add": lambda self, o: None})()

        out = billing.apply_event(db, _sub_event(
            "customer.subscription.updated", price="price_unknown"))

        assert a.plan_tier == "free"
        assert "unmapped" in out

    def test_an_event_for_an_unknown_customer_is_a_no_op(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Stripe accounts can have customers we did not create — a test-mode
        leftover, or a customer made by hand in the dashboard."""
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: None)
        db = type("DB", (), {"add": lambda self, o: None})()
        assert billing.apply_event(db, _sub_event(
            "customer.subscription.updated", price="price_m")) == "no-account"


class TestHandledEvents:
    def test_only_the_four_events_we_act_on_are_listed(self) -> None:
        """Anything outside this set gets a 200 and is dropped. Returning an
        error for an event we do not care about would make Stripe retry it
        forever."""
        assert billing.HANDLED_EVENTS == {
            "checkout.session.completed",
            "customer.subscription.updated",
            "customer.subscription.deleted",
            "invoice.payment_failed",
        }


class TestNotConfigured:
    def test_checkout_refuses_without_a_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Unset keys must fail loudly at call time, not at import — the app has
        to boot and serve everything else."""
        monkeypatch.setattr(billing.settings, "stripe_secret_key", "")
        assert billing.configured() is False
        with pytest.raises(billing.BillingNotConfigured):
            billing._client()

    def test_verify_event_refuses_without_a_webhook_secret(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The signature is the ONLY authentication on a public route. Without
        the secret it must fail closed rather than accept anything."""
        monkeypatch.setattr(billing.settings, "stripe_webhook_secret", "")
        with pytest.raises(billing.BillingNotConfigured):
            billing.verify_event(b"{}", "sig")
