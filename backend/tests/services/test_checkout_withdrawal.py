"""The Art. 8(8) express request on checkout — the only thing standing between
a pro-rata refund and a full one.

Background (`docs/24-legal-research.md` §1). CJEU *Sky Österreich Fernsehen*
(C-234/25, 2026-07-09) puts a dynamic, personalised subscription on the "digital
service" side of the line, so the Art. 16(m) waiver every SaaS checkout relies on
is unavailable here and the 14-day withdrawal right survives every purchase.
Art. 14(3) lets us keep a proportionate amount when someone withdraws — but only
where they expressly asked us to begin supplying during the period. Without that
request, Art. 14(4)(a) says they bear NO cost, so a consumer who used the product
daily and withdrew on day 13 would be refunded in full.

That makes this a value-carrying path with, until now, zero test coverage —
`create_checkout_session` had none at all, which is also why the `managed_payments`
kwarg was never pinned. Both are covered here.
"""

from __future__ import annotations

from datetime import UTC

import pytest

from app.models.account import Account
from app.services import billing


def _account() -> Account:
    a = Account(email="x@example.com", plan_tier="free")
    a.billing_exempt = False
    a.subscription_status = "active"
    a.stripe_customer_id = "cus_123"
    a.stripe_subscription_id = None
    a.interface_language = "en"
    return a


class _CreatedSession:
    """Attribute access, not a dict — the SDK returns a StripeObject and the
    caller reads `session.url`. A dict-shaped fake passes while the real thing
    would `AttributeError`, which is precisely how the `construct_event` bug
    reached production in #96 with 900+ green tests behind it."""

    def __init__(self, url: str) -> None:
        self.url = url


class _FakeSession:
    """Captures the kwargs Checkout was called with."""

    created: dict = {}

    @staticmethod
    def create(**kwargs):
        _FakeSession.created = kwargs
        return _CreatedSession("https://checkout.stripe.test/s/abc")


class _FakeCheckout:
    Session = _FakeSession


class _FakeStripe:
    checkout = _FakeCheckout


@pytest.fixture
def stripe(monkeypatch) -> type[_FakeStripe]:
    _FakeSession.created = {}
    monkeypatch.setattr(billing, "_client", lambda: _FakeStripe)
    monkeypatch.setattr(billing, "ensure_customer", lambda db, a: "cus_123")
    monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "price_m")
    monkeypatch.setattr(billing.settings, "stripe_price_pro_quarterly", "price_q")
    monkeypatch.setattr(billing.settings, "base_url", "https://clarumen.test")
    return _FakeStripe


class TestTheExpressRequestIsMandatory:
    def test_refuses_to_build_a_session_without_it(self, stripe) -> None:
        # Not a degraded checkout — a checkout we could not lawfully charge
        # proportionately against. Refusing is the only correct behaviour.
        with pytest.raises(ValueError, match="Art. 8.8. express request"):
            billing.create_checkout_session(
                None, _account(), plan="pro_monthly", immediate_performance_requested=False
            )

    def test_nothing_reaches_stripe_when_it_is_missing(self, stripe) -> None:
        with pytest.raises(ValueError):
            billing.create_checkout_session(
                None, _account(), plan="pro_monthly", immediate_performance_requested=False
            )
        assert _FakeSession.created == {}, "a session must not be created at all"

    def test_it_is_keyword_only_so_it_cannot_be_passed_by_accident(self) -> None:
        import inspect

        sig = inspect.signature(billing.create_checkout_session)
        param = sig.parameters["immediate_performance_requested"]
        assert param.kind is inspect.Parameter.KEYWORD_ONLY
        assert param.default is inspect.Parameter.empty, "must be required, not defaulted"


class TestTheEvidenceIsRecorded:
    def test_metadata_carries_the_request_and_a_timestamp(self, stripe) -> None:
        billing.create_checkout_session(
            None, _account(), plan="pro_monthly", immediate_performance_requested=True
        )
        meta = _FakeSession.created["metadata"]
        assert meta["immediate_perf_requested"] == "true"
        # Stored against the transaction rather than in our tables: the
        # retention sweep anonymises `auth_events` and `events` at 90 days, so
        # neither would survive long enough to answer a dispute.
        assert meta["immediate_perf_requested_at"], "the timestamp is the evidence"

    def test_the_timestamp_is_parseable_utc(self, stripe) -> None:
        from datetime import datetime

        billing.create_checkout_session(
            None, _account(), plan="pro_monthly", immediate_performance_requested=True
        )
        stamp = _FakeSession.created["metadata"]["immediate_perf_requested_at"]
        parsed = datetime.fromisoformat(stamp)
        assert parsed.tzinfo is not None, "a naive timestamp is not evidence of when"
        assert parsed.tzinfo.utcoffset(parsed) == UTC.utcoffset(None)

    def test_metadata_still_carries_what_the_webhook_reads(self, stripe) -> None:
        # Regression guard: adding the withdrawal keys must not displace the
        # account/plan pair the webhook and the audit meta rely on.
        a = _account()
        billing.create_checkout_session(
            None, a, plan="pro_quarterly", immediate_performance_requested=True
        )
        meta = _FakeSession.created["metadata"]
        assert meta["account_id"] == str(a.id)
        assert meta["plan"] == "pro_quarterly"


class TestTheSessionShapeStaysLawful:
    """`create_checkout_session` had no coverage at all before 2026-08-25, so
    these pin the properties whose loss would be silent and expensive."""

    def test_managed_payments_is_on(self, stripe) -> None:
        # Merchant of record. Without it Stripe rejects the session rather than
        # falling back — but if the kwarg were dropped, we would be selling
        # across the EU with nobody remitting the VAT.
        billing.create_checkout_session(
            None, _account(), plan="pro_monthly", immediate_performance_requested=True
        )
        assert _FakeSession.created["managed_payments"] == {"enabled": True}

    def test_none_of_the_params_managed_payments_forbids_are_set(self, stripe) -> None:
        billing.create_checkout_session(
            None, _account(), plan="pro_monthly", immediate_performance_requested=True
        )
        forbidden = {
            "automatic_tax",
            "tax_id_collection",
            "payment_method_types",
            "customer_update",
            "invoice_creation",
        }
        assert forbidden.isdisjoint(_FakeSession.created)

    def test_the_price_comes_from_config_not_the_plan_string(self, stripe) -> None:
        billing.create_checkout_session(
            None, _account(), plan="pro_monthly", immediate_performance_requested=True
        )
        assert _FakeSession.created["line_items"] == [{"price": "price_m", "quantity": 1}]

    def test_an_unconfigured_plan_raises_rather_than_charging_wrongly(
        self, stripe, monkeypatch
    ) -> None:
        monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "")
        with pytest.raises(billing.BillingNotConfigured):
            billing.create_checkout_session(
                None, _account(), plan="pro_monthly", immediate_performance_requested=True
            )
