"""The Art. 8(7) confirmation of the concluded contract, on a durable medium.

Why this exists (`docs/24-legal-research.md`, extended 2026-08-26). Art. 8(7)(a)
requires the trader to confirm all the Art. 6(1) information on a **durable
medium**, at the latest when performance begins. The rewritten Terms carry that
information — but CJEU *Content Services* (C-49/11) held that a website behind a
hyperlink is not a durable medium: the trader can alter it, so the consumer
cannot possess and reproduce it unchanged. Only something delivered counts.

The stake is the same as the express request. Art. 14(4)(a) gives a withdrawing
consumer a FULL refund where the trader failed to supply the required
information *or* captured no express request. The checkbox fixed the second
condition; this email is the first.
"""

from __future__ import annotations

import pytest

from app.models.account import Account
from app.services import billing, mailer


def _account() -> Account:
    a = Account(email="buyer@example.com", plan_tier="free")
    a.billing_exempt = False
    a.subscription_status = "active"
    a.stripe_customer_id = "cus_123"
    a.stripe_subscription_id = None
    a.interface_language = "en"
    return a


def _checkout_event(plan: str = "pro_monthly", eid: str = "evt_1") -> dict:
    """A checkout.session.completed — the session carries no line items, so the
    tier comes from metadata."""
    return {
        "id": eid,
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_1",
                "customer": "cus_123",
                "subscription": "sub_1",
                "payment_status": "paid",
                "metadata": {"plan": plan, "account_id": "a"},
            }
        },
    }


def _update_event(price: str = "price_m", eid: str = "evt_2") -> dict:
    return {
        "id": eid,
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_1",
                "customer": "cus_123",
                "items": {"data": [{"price": {"id": price}}]},
            }
        },
    }


@pytest.fixture
def wired(monkeypatch):
    """Route apply_event at our fake account and capture confirmation sends."""
    account = _account()
    sent: list[dict] = []

    monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: account)
    monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "price_m")
    monkeypatch.setattr(billing.settings, "stripe_price_pro_quarterly", "price_q")
    monkeypatch.setattr(billing, "attach_quarterly_schedule", lambda sub: "sched_1")
    monkeypatch.setattr(
        mailer,
        "send_purchase_confirmation",
        lambda **kw: sent.append(kw),
    )
    db = type("DB", (), {"add": lambda self, o: None})()
    return account, sent, db


class TestItIsSentOnAPurchase:
    def test_checkout_completion_confirms_the_contract(self, wired) -> None:
        account, sent, db = wired
        billing.apply_event(db, _checkout_event())

        assert len(sent) == 1
        assert sent[0]["to"] == account.email
        assert sent[0]["plan"] == "pro_monthly"

    def test_it_follows_the_account_language(self, wired, monkeypatch) -> None:
        account, sent, db = wired
        account.interface_language = "it"
        billing.apply_event(db, _checkout_event())
        assert sent[0]["language"] == "it"

    def test_a_null_language_does_not_crash_the_webhook(self, wired) -> None:
        account, sent, db = wired
        account.interface_language = None
        billing.apply_event(db, _checkout_event())
        assert sent[0]["language"] == "en"


class TestItIsNotSentOtherwise:
    def test_a_subscription_update_is_not_a_new_contract(self, wired) -> None:
        """`customer.subscription.updated` fires for card changes and metadata
        edits. Confirming a contract that was not just concluded is both wrong
        and spam."""
        _account_, sent, db = wired
        billing.apply_event(db, _update_event())
        assert sent == []

    def test_an_unmapped_price_sends_nothing(self, wired) -> None:
        # We could not tell what they bought, so we cannot describe it in a
        # contract confirmation. The ERROR log is the alert; mail is not.
        _account_, sent, db = wired
        billing.apply_event(db, _update_event(price="price_unknown"))
        assert sent == []


class TestAMailFailureDoesNotBreakTheEntitlement:
    def test_the_tier_still_moves_when_mail_raises(self, wired, monkeypatch) -> None:
        """A mail outage must not roll back a correct entitlement, and must not
        make Stripe retry an event we applied properly."""
        account, _sent, db = wired

        def _boom(**_kw):
            raise RuntimeError("resend down")

        monkeypatch.setattr(mailer, "send_purchase_confirmation", _boom)

        outcome = billing.apply_event(db, _checkout_event())

        assert account.plan_tier == "pro_monthly"
        assert outcome.startswith("tier=pro_monthly")

    def test_the_failure_is_logged_at_error_not_swallowed(self, wired, monkeypatch, caplog) -> None:
        # A silent failure leaves the consumer without the Art. 6(1) information
        # on a durable medium, which under Art. 14(4)(a) makes a withdrawal a
        # FULL refund. That is not a debug-level event.
        _account_, _sent, db = wired

        def _boom(**_kw):
            raise RuntimeError("resend down")

        monkeypatch.setattr(mailer, "send_purchase_confirmation", _boom)
        with caplog.at_level("ERROR"):
            billing.apply_event(db, _checkout_event())
        assert any(r.levelname == "ERROR" for r in caplog.records)
        assert "durable" in caplog.text.lower()


class TestTheModelFormFollowsAnnexIB:
    """Annex I(B) prescribes the model withdrawal form's fields. A form that
    reads better but omits a required one is not the model form."""

    def _text(self, lang: str = "en") -> str:
        captured: dict = {}

        def _capture(to, subject, html, text, *, what):
            captured["text"] = text

        import app.services.mailer as m

        original = m._send
        m._send = _capture
        try:
            m.send_purchase_confirmation(to="x@example.com", plan="pro_monthly", language=lang)
        finally:
            m._send = original
        return captured["text"]

    @pytest.mark.parametrize(
        "field",
        [
            "I/We hereby give notice that I/We withdraw",
            "Ordered on",
            "Name of consumer(s)",
            "Address of consumer(s)",
            "Signature of consumer(s)",
            "Date",
        ],
    )
    def test_every_annex_field_is_present(self, field: str) -> None:
        assert field in self._text()

    def test_it_names_the_service_purchased(self) -> None:
        # Annex I(B): "for the provision of the following service".
        text = self._text()
        assert "provision of the following service" in text
        assert "Clarumen Pro" in text

    def test_the_withdrawal_right_and_its_cost_are_both_stated(self) -> None:
        text = self._text().lower()
        assert "14 days" in text
        # The pro-rata consequence of the express request — the thing that makes
        # a withdrawal proportionate rather than free.
        assert "proportionate" in text

    @pytest.mark.parametrize("lang", ["en", "it", "es", "fr"])
    def test_all_four_languages_produce_a_form(self, lang: str) -> None:
        assert "Clarumen Pro" in self._text(lang)

    def test_an_unknown_language_falls_back_rather_than_failing(self) -> None:
        assert "Clarumen Pro" in self._text("de")
