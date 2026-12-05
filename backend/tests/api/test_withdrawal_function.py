"""The withdrawal function required by art. 6:230oa BW.

Not the cancel button. Cancelling stops the next renewal and the consumer keeps
access to the period they paid for; withdrawing unwinds the contract, ends access
now and triggers a refund. Dutch law requires the second to exist as its own
clearly-labelled control on the online interface, with prescribed fields, a
separate confirmation step, availability throughout the period, and a receipt
restating the declaration's content and the date and time of submission.

Found on 2026-08-26 by reading the Dutch transposition. The Directive text alone
does not surface it — which is why these tests name the article rather than a
ticket.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.api import billing as billing_api
from app.models.account import Account
from app.services import billing


def _account(**kw) -> Account:
    a = Account(
        email=kw.pop("email", "buyer@example.com"),
        plan_tier=kw.pop("plan_tier", "pro_monthly"),
    )
    a.billing_exempt = False
    a.subscription_status = "active"
    a.stripe_customer_id = "cus_1"
    a.stripe_subscription_id = kw.pop("sub", "sub_1")
    a.interface_language = "en"
    a.name = "Jane Doe"
    a.subscription_started_at = kw.pop("started", datetime.now(UTC))
    for k, v in kw.items():
        setattr(a, k, v)
    return a


class TestTheWindow:
    def test_open_immediately_after_purchase(self) -> None:
        assert billing.withdrawal_open(_account()) is True

    def test_open_on_day_thirteen(self) -> None:
        a = _account(started=datetime.now(UTC) - timedelta(days=13))
        assert billing.withdrawal_open(a) is True

    def test_closed_after_fourteen_days(self) -> None:
        a = _account(started=datetime.now(UTC) - timedelta(days=14, minutes=1))
        assert billing.withdrawal_open(a) is False

    def test_closed_when_no_contract_was_ever_concluded(self) -> None:
        assert billing.withdrawal_open(_account(started=None)) is False

    def test_closed_for_a_free_account_even_with_a_stale_timestamp(self) -> None:
        """A free account concluded no paid contract, whatever the column says —
        e.g. someone who bought, withdrew, and is now back on free."""
        a = _account(plan_tier="free", started=datetime.now(UTC))
        assert billing.withdrawal_open(a) is False

    def test_the_deadline_is_fourteen_days_from_conclusion(self) -> None:
        """art. 6:230o(1)(a): for a services contract the clock runs from the day
        the contract is concluded, not from first use."""
        start = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)
        a = _account(started=start)
        assert billing.withdrawal_deadline(a) == start + timedelta(days=14)

    def test_no_deadline_without_a_contract(self) -> None:
        assert billing.withdrawal_deadline(_account(started=None)) is None


class TestTheContractStartIsRecorded:
    def test_checkout_stamps_the_conclusion_date(self, monkeypatch) -> None:
        a = _account(plan_tier="free", started=None)
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: a)
        monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "price_m")
        monkeypatch.setattr(billing.settings, "stripe_price_pro_quarterly", "price_q")
        monkeypatch.setattr(billing, "attach_quarterly_schedule", lambda s: "sch_1")
        import app.services.mailer as mailer

        monkeypatch.setattr(mailer, "send_purchase_confirmation", lambda **kw: None)
        db = type("DB", (), {"add": lambda self, o: None})()

        billing.apply_event(
            db,
            {
                "id": "evt_1",
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "id": "cs_1",
                        "customer": "cus_1",
                        "subscription": "sub_1",
                        "payment_status": "paid",
                        "metadata": {"plan": "pro_monthly"},
                    }
                },
            },
        )
        assert a.subscription_started_at is not None

    def test_a_card_change_does_not_restart_the_window(self, monkeypatch) -> None:
        """`customer.subscription.updated` fires for card and metadata edits. A
        new card is not a new contract, and restarting the window would hand back
        a withdrawal right that had expired."""
        original = datetime(2026, 8, 1, tzinfo=UTC)
        a = _account(started=original)
        monkeypatch.setattr(billing, "_account_for_customer", lambda db, c: a)
        monkeypatch.setattr(billing.settings, "stripe_price_pro_monthly", "price_m")
        monkeypatch.setattr(billing.settings, "stripe_price_pro_quarterly", "price_q")
        db = type("DB", (), {"add": lambda self, o: None})()

        billing.apply_event(
            db,
            {
                "id": "evt_2",
                "type": "customer.subscription.updated",
                "data": {
                    "object": {
                        "id": "sub_1",
                        "customer": "cus_1",
                        "items": {"data": [{"price": {"id": "price_m"}}]},
                    }
                },
            },
        )
        assert a.subscription_started_at == original


class TestCancellationSemantics:
    def test_withdrawal_cancels_immediately_not_at_period_end(self, monkeypatch) -> None:
        """The portal's cancel is `cancel_at_period_end`, correct for an ordinary
        cancellation. A withdrawal unwinds the contract, so access ends now."""
        deleted: list[str] = []

        class _Sub:
            @staticmethod
            def delete(sub_id):
                deleted.append(sub_id)

        monkeypatch.setattr(billing, "_client", lambda: type("S", (), {"Subscription": _Sub}))
        a = _account()

        assert billing.cancel_subscription_now(a) == "cancelled"
        assert deleted == ["sub_1"]
        assert a.plan_tier == "free"
        assert a.stripe_subscription_id is None
        # A withdrawn customer is an ordinary free account, not a suspended one.
        assert a.subscription_status == "active"

    def test_an_already_gone_subscription_is_not_an_error(self, monkeypatch) -> None:
        class _Sub:
            @staticmethod
            def delete(sub_id):
                raise RuntimeError("resource_missing: no such subscription")

        monkeypatch.setattr(billing, "_client", lambda: type("S", (), {"Subscription": _Sub}))
        monkeypatch.setattr(billing, "_is_missing_resource", lambda e: True)
        assert billing.cancel_subscription_now(_account()) == "already-gone"

    def test_no_subscription_is_a_no_op(self) -> None:
        assert billing.cancel_subscription_now(_account(sub=None)) == "no-subscription"


class TestTheEndpoint:
    def test_an_unconfirmed_submission_is_refused(self) -> None:
        """art. 6:230oa(3) makes confirmation a separate act. A request arriving
        without it means the client skipped that step."""
        from fastapi import HTTPException

        body = billing_api.WithdrawBody(
            consumer_name="Jane", confirm_email="j@example.com", confirmed=False
        )
        with pytest.raises(HTTPException) as e:
            billing_api.withdraw(body, _account(), None)
        assert e.value.status_code == 422

    def test_outside_the_window_it_is_refused(self) -> None:
        from fastapi import HTTPException

        body = billing_api.WithdrawBody(
            consumer_name="Jane", confirm_email="j@example.com", confirmed=True
        )
        stale = _account(started=datetime.now(UTC) - timedelta(days=30))
        with pytest.raises(HTTPException) as e:
            billing_api.withdraw(body, stale, None)
        assert e.value.status_code == 409

    def test_the_server_re_checks_rather_than_trusting_the_ui(self) -> None:
        """The component hides itself outside the period, but that is
        presentation. The eligibility check is repeated server-side because the
        UI is not a control."""
        import inspect

        src = inspect.getsource(billing_api.withdraw)
        assert "withdrawal_open" in src


class TestEligibilityEndpoint:
    def test_closed_returns_no_prefill(self) -> None:
        out = billing_api.withdrawal_eligibility(_account(started=None))
        assert out.open is False
        assert out.suggested_email is None

    def test_open_returns_the_three_prescribed_fields(self) -> None:
        """art. 6:230oa(2)(a)-(c): name, data identifying the contract, and the
        electronic means of confirmation."""
        out = billing_api.withdrawal_eligibility(_account())
        assert out.open is True
        assert out.suggested_name == "Jane Doe"
        assert out.plan_tier == "pro_monthly"
        assert out.contract_started_at is not None
        assert out.suggested_email == "buyer@example.com"


class TestTheReceiptRestatesTheDeclaration:
    """art. 6:230oa(4): confirmation must state the content of the declaration
    AND the date and time of submission — not merely that something arrived."""

    def _text(self, lang: str = "en") -> str:
        import app.services.mailer as m

        captured: dict = {}

        def _capture(to, subject, html, text, *, what):
            captured["text"] = text

        original = m._send
        m._send = _capture
        try:
            m.send_withdrawal_receipt(
                to="j@example.com",
                consumer_name="Jane Doe",
                contract="pro_monthly (started 2026-08-20)",
                submitted_at="2026-08-26 09:15 UTC",
                language=lang,
            )
        finally:
            m._send = original
        return captured["text"]

    def test_it_restates_the_name(self) -> None:
        assert "Jane Doe" in self._text()

    def test_it_restates_the_contract(self) -> None:
        assert "pro_monthly" in self._text()

    def test_it_states_the_submission_time(self) -> None:
        assert "2026-08-26 09:15 UTC" in self._text()

    def test_it_promises_the_refund_window(self) -> None:
        assert "14" in self._text()

    def test_it_asks_the_consumer_to_stop_using_the_service(self) -> None:
        # art. 6:230s(7): after withdrawal the consumer refrains from using the
        # digital service. A protection we are entitled to and should state.
        assert "stop using" in self._text().lower()

    @pytest.mark.parametrize("lang", ["en", "it", "es", "fr"])
    def test_all_four_languages_restate_the_declaration(self, lang: str) -> None:
        assert "Jane Doe" in self._text(lang)
        assert "2026-08-26 09:15 UTC" in self._text(lang)
