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


def _sub_event(
    etype: str,
    *,
    price: str,
    customer: str = "cus_123",
    eid: str = "evt_1",
    status: str | None = "active",
) -> dict:
    obj: dict = {
        "id": "sub_123",
        "customer": customer,
        "items": {"data": [{"price": {"id": price}}]},
    }
    if status is not None:
        obj["status"] = status
    return {"id": eid, "type": etype, "data": {"object": obj}}


def _checkout_event(etype: str, *, payment_status: str, plan: str = "pro_monthly") -> dict:
    return {
        "id": "evt_c",
        "type": etype,
        "data": {
            "object": {
                "id": "cs_123",
                "customer": "cus_123",
                "subscription": "sub_123",
                "payment_status": payment_status,
                "metadata": {"plan": plan},
            }
        },
    }


_DB = type("DB", (), {"add": lambda self, o: None})


class TestPaymentIsVerifiedBeforeGranting:
    """Pre-launch audit #7: the webhook used to grant the paid tier on any
    `customer.subscription.updated` and any `checkout.session.completed`,
    whatever the subscription or payment status said."""

    @pytest.fixture(autouse=True)
    def _prices(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "price_m")
        monkeypatch.setattr(billing.settings, "stripe_price_pro_quarterly", "price_q")
        monkeypatch.setattr(billing, "attach_quarterly_schedule", lambda sub_id: None)

    def _bind(self, monkeypatch: pytest.MonkeyPatch, a: Account) -> None:
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: a)

    @pytest.mark.parametrize("status", ["active", "trialing"])
    def test_an_entitled_subscription_grants_and_reinstates(
        self, monkeypatch: pytest.MonkeyPatch, status: str
    ) -> None:
        a = _account(plan_tier="free", subscription_status="inactive")
        self._bind(monkeypatch, a)
        billing.apply_event(_DB(), _sub_event(
            "customer.subscription.updated", price="price_m", status=status))
        assert a.plan_tier == "pro_monthly"
        assert a.subscription_status == "active"

    @pytest.mark.parametrize("status", ["past_due", "unpaid"])
    def test_a_delinquent_subscription_suspends_and_never_reactivates(
        self, monkeypatch: pytest.MonkeyPatch, status: str
    ) -> None:
        """The dunning race: `invoice.payment_failed` suspended the account,
        then this event arrived and used to switch it back on."""
        a = _account(plan_tier="pro_monthly", subscription_status="inactive")
        self._bind(monkeypatch, a)
        billing.apply_event(_DB(), _sub_event(
            "customer.subscription.updated", price="price_m", status=status))
        assert a.subscription_status == "inactive"
        assert a.plan_tier == "pro_monthly", "dunning suspends; it does not downgrade"

    @pytest.mark.parametrize("status", ["past_due", "unpaid"])
    def test_a_delinquent_subscription_suspends_an_active_account(
        self, monkeypatch: pytest.MonkeyPatch, status: str
    ) -> None:
        a = _account(plan_tier="pro_monthly", subscription_status="active")
        self._bind(monkeypatch, a)
        billing.apply_event(_DB(), _sub_event(
            "customer.subscription.updated", price="price_m", status=status))
        assert a.subscription_status == "inactive"

    @pytest.mark.parametrize("status", ["incomplete", "incomplete_expired", "paused", None])
    def test_other_states_grant_nothing(
        self, monkeypatch: pytest.MonkeyPatch, status: str | None
    ) -> None:
        a = _account(plan_tier="free", subscription_status="active")
        self._bind(monkeypatch, a)
        out = billing.apply_event(_DB(), _sub_event(
            "customer.subscription.updated", price="price_m", status=status))
        assert a.plan_tier == "free"
        assert a.subscription_status == "active"
        assert "ignored" in out

    def test_an_unpaid_checkout_grants_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        a = _account(plan_tier="free")
        self._bind(monkeypatch, a)
        out = billing.apply_event(_DB(), _checkout_event(
            "checkout.session.completed", payment_status="unpaid"))
        assert a.plan_tier == "free"
        assert a.stripe_subscription_id is None
        assert "not-paid" in out

    @pytest.mark.parametrize(
        "etype", ["checkout.session.completed", "checkout.session.async_payment_succeeded"]
    )
    def test_a_paid_checkout_grants(self, monkeypatch: pytest.MonkeyPatch, etype: str) -> None:
        from app.services import mailer

        monkeypatch.setattr(mailer, "send_purchase_confirmation", lambda **k: None)
        a = _account(plan_tier="free")
        self._bind(monkeypatch, a)
        billing.apply_event(_DB(), _checkout_event(etype, payment_status="paid"))
        assert a.plan_tier == "pro_monthly"
        assert a.stripe_subscription_id == "sub_123"
        assert a.subscription_started_at is not None

    def test_a_failed_async_payment_changes_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        a = _account(plan_tier="free")
        self._bind(monkeypatch, a)
        billing.apply_event(_DB(), _checkout_event(
            "checkout.session.async_payment_failed", payment_status="unpaid"))
        assert a.plan_tier == "free"
        assert a.subscription_status == "active"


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
    def test_only_the_events_we_act_on_are_listed(self) -> None:
        """Anything outside this set gets a 200 and is dropped. Returning an
        error for an event we do not care about would make Stripe retry it
        forever."""
        assert billing.HANDLED_EVENTS == {
            "checkout.session.completed",
            "checkout.session.async_payment_succeeded",
            "checkout.session.async_payment_failed",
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


class TestDependencyIsActuallyInstalled:
    """The gap that let a missing dependency ship green (2026-08-23).

    `stripe` was added to pyproject.toml but `uv.lock` was never regenerated.
    The Dockerfile builds with `uv export --frozen`, which uses the lock as-is,
    so the export omitted it, the image shipped without it, and the build
    succeeded. In production every webhook then failed.

    906 tests passed throughout, because the only import is lazy — inside
    `_client()`, deliberately, so the worker and cron do not load a payments SDK
    they never use — and no test ever calls it. Laziness bought a cheaper import
    and cost the one check that would have caught this.

    So the check is explicit instead. It also fails on a developer machine where
    `uv sync` has not been re-run, which is the same defect one step earlier.
    """

    def test_the_stripe_sdk_can_be_imported(self) -> None:
        import importlib.util

        assert importlib.util.find_spec("stripe") is not None, (
            "stripe is declared in pyproject.toml but not installed — run "
            "`uv lock && uv sync --frozen --extra dev`. The Docker build uses "
            "`uv export --frozen`, so an unregenerated uv.lock ships an image "
            "without it AND still succeeds."
        )

    def test_a_missing_sdk_reads_as_not_configured_not_as_a_bad_signature(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An absent SDK must raise BillingNotConfigured, which the route turns
        into a 503. Letting ImportError escape produced a 400 "Invalid
        signature" — an operator fault reported as a caller fault, which points
        debugging at the signing secret instead of at the build."""
        import builtins

        monkeypatch.setattr(billing.settings, "stripe_secret_key", "sk_test_x")
        real_import = builtins.__import__

        def _no_stripe(name, *args, **kwargs):
            if name == "stripe":
                raise ImportError("No module named 'stripe'")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", _no_stripe)
        with pytest.raises(billing.BillingNotConfigured):
            billing._client()


class TestVerifyEventReturnsAPlainDict:
    """The bug the dict fixtures in this file could never catch (2026-08-23).

    `stripe.Webhook.construct_event` returns a `stripe.Event`, and StripeObject
    deliberately refuses `.get()` — it raises AttributeError telling you to call
    `.to_dict()`. Every handler here is written against dicts, so the first real
    webhook 500'd in production while all 906 tests passed: the fixtures were
    dicts, so they asserted my assumption rather than the SDK's behaviour.

    A test is only as good as the fidelity of what it feeds in. These use a real
    StripeObject, which is the thing production actually hands the code.
    """

    def test_a_stripe_object_rejects_dict_access(self) -> None:
        """Pins the SDK behaviour the handlers must never be handed directly.
        If a future SDK version makes StripeObject dict-like, this fails and
        tells us the workaround can be simplified."""
        from stripe import StripeObject

        obj = StripeObject.construct_from({"id": "evt_1", "type": "x"}, "k")
        with pytest.raises(AttributeError, match="not a dict"):
            obj.get("type")

    def test_verify_event_hands_back_something_the_handlers_can_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """End to end through verify_event with signature checking stubbed: the
        return value must support `.get()` AND nested reads, because
        `_tier_from_subscription` walks data.object.items.data[].price.id."""
        import json as _json

        monkeypatch.setattr(billing.settings, "stripe_secret_key", "sk_test_x")
        monkeypatch.setattr(billing.settings, "stripe_webhook_secret", "whsec_x")

        payload = _json.dumps({
            "id": "evt_1",
            "type": "customer.subscription.updated",
            "data": {"object": {
                "id": "sub_1", "customer": "cus_1",
                "items": {"data": [{"price": {"id": "price_m"}}]},
            }},
        }).encode()

        class _FakeWebhook:
            @staticmethod
            def construct_event(*_a, **_kw):
                from stripe import StripeObject
                # Returns an OBJECT, exactly as the real SDK does.
                return StripeObject.construct_from(_json.loads(payload), "k")

        class _FakeStripe:
            Webhook = _FakeWebhook

        monkeypatch.setattr(billing, "_client", lambda: _FakeStripe)

        event = billing.verify_event(payload, "sig")

        assert isinstance(event, dict)
        assert event.get("type") == "customer.subscription.updated"
        # The nested walk that `_tier_from_subscription` performs.
        obj = event["data"]["object"]
        assert obj["items"]["data"][0]["price"]["id"] == "price_m"

    def test_verification_runs_before_the_payload_is_parsed(self) -> None:
        """Parsing first would mean acting on unverified bytes. The
        construct_event call must precede json.loads in the source."""
        import inspect

        src = inspect.getsource(billing.verify_event)
        assert src.index("construct_event") < src.index("json.loads")


class _FakeCustomer:
    """Stand-in for `stripe.Customer`, recording what delete() was called with."""

    def __init__(self, raises: Exception | None = None) -> None:
        self.raises = raises
        self.deleted: list[str] = []

    def delete(self, customer_id: str) -> None:
        self.deleted.append(customer_id)
        if self.raises is not None:
            raise self.raises


class _FakeStripe:
    def __init__(self, customer: _FakeCustomer) -> None:
        self.Customer = customer


def _missing(code: str = "resource_missing") -> Exception:
    exc = RuntimeError("No such customer")
    exc.code = code  # type: ignore[attr-defined]
    return exc


class TestCloseCustomer:
    """Deleting an account must also end its billing.

    The failure this guards against is silent and expensive: the account row
    carries `stripe_customer_id`, which is the only join from a Stripe event
    back to us. Drop the row without closing Stripe and the subscription keeps
    charging a card that nothing can be reconciled against — and the customer
    object, which holds the email, outlives an Art. 17 erasure.
    """

    def test_account_without_a_customer_never_touches_stripe(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The common case today: nobody has reached checkout. It must not even
        # require Stripe to be configured, or deletion would 503 for everyone.
        def _boom():
            raise AssertionError("_client() must not be called without a customer id")

        monkeypatch.setattr(billing, "_client", _boom)
        a = _account(stripe_customer_id=None)
        assert billing.close_customer(a) == "no-customer"

    def test_deletes_the_customer(self, monkeypatch: pytest.MonkeyPatch) -> None:
        cust = _FakeCustomer()
        monkeypatch.setattr(billing, "_client", lambda: _FakeStripe(cust))
        a = _account(stripe_customer_id="cus_abc")
        assert billing.close_customer(a) == "deleted"
        # One call, with the id off the account — not a lookup by email.
        assert cust.deleted == ["cus_abc"]

    def test_missing_customer_is_success_not_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Already deleted, or created in the other Stripe mode. Nothing left to
        # cancel, so blocking the user's deletion on it would be wrong.
        cust = _FakeCustomer(raises=_missing())
        monkeypatch.setattr(billing, "_client", lambda: _FakeStripe(cust))
        a = _account(stripe_customer_id="cus_gone")
        assert billing.close_customer(a) == "already-gone"

    def test_any_other_stripe_error_propagates(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Must NOT be swallowed. The caller relies on this raising to abort the
        # row delete; swallowing here is exactly how the ghost subscription is
        # created.
        cust = _FakeCustomer(raises=_missing(code="api_error"))
        monkeypatch.setattr(billing, "_client", lambda: _FakeStripe(cust))
        a = _account(stripe_customer_id="cus_abc")
        with pytest.raises(RuntimeError):
            billing.close_customer(a)

    def test_unconfigured_billing_raises_when_a_customer_exists(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # An operator problem, and it must surface as one rather than letting
        # the account go while the subscription lives on.
        def _unconfigured():
            raise billing.BillingNotConfigured("STRIPE_SECRET_KEY is not set")

        monkeypatch.setattr(billing, "_client", _unconfigured)
        a = _account(stripe_customer_id="cus_abc")
        with pytest.raises(billing.BillingNotConfigured):
            billing.close_customer(a)


class TestPaymentLiftsOnlyPaymentSuspensions:
    """Owner decision Dec 5 2026 (0269): an admin suspension (abuse, fraud)
    survives Stripe events; only a payment-caused one is lifted by paying."""

    @pytest.fixture(autouse=True)
    def _prices(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "price_m")
        monkeypatch.setattr(billing, "attach_quarterly_schedule", lambda sub_id: None)

    def test_card_update_does_not_lift_an_admin_suspension(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        a = _account(subscription_status="inactive", suspension_reason="admin")
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: a)
        billing.apply_event(_DB(), _sub_event("customer.subscription.updated", price="price_m"))
        assert a.subscription_status == "inactive"
        assert a.suspension_reason == "admin"
        assert a.plan_tier == "pro_monthly", "entitlement still follows the payment"

    def test_payment_lifts_a_payment_suspension(self, monkeypatch: pytest.MonkeyPatch) -> None:
        a = _account(subscription_status="inactive", suspension_reason="payment")
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: a)
        billing.apply_event(_DB(), _sub_event("customer.subscription.updated", price="price_m"))
        assert a.subscription_status == "active"
        assert a.suspension_reason is None

    def test_dunning_records_payment_reason(self, monkeypatch: pytest.MonkeyPatch) -> None:
        a = _account(plan_tier="pro_monthly")
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: a)
        billing.apply_event(_DB(), _sub_event(
            "customer.subscription.updated", price="price_m", status="past_due"))
        assert a.suspension_reason == "payment"

    def test_dunning_never_downgrades_an_admin_reason(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        a = _account(subscription_status="inactive", suspension_reason="admin")
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: a)
        billing.apply_event(_DB(), _sub_event(
            "customer.subscription.updated", price="price_m", status="past_due"))
        assert a.suspension_reason == "admin"
