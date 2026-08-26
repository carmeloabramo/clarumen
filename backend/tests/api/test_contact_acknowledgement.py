"""Acknowledging receipt of anything submitted through the contact form.

Required, not courtesy. CRD Annex I(A) instruction 3: where a trader offers
electronic submission of a withdrawal on its website — which we do, since both
`Terms.tsx` and `Privacy.tsx` point at `/contact` — the withdrawal instructions
must promise *"an acknowledgement of receipt of such a withdrawal on a durable
medium (e.g. by e-mail) without delay."*

Until 2026-08-26 the contact form mailed the founder and sent the submitter
nothing, so a withdrawal made through our own site was never acknowledged.

The acknowledgement goes to EVERY contact submission rather than only ones
labelled a withdrawal, because a withdrawal needs no particular form of words —
"any other unequivocal statement" counts — and making compliance depend on the
user's phrasing would be a poor design.
"""

from __future__ import annotations

import pytest

from app.api import leads as leads_api


@pytest.fixture
def captured(monkeypatch):
    """Capture both mails the endpoint can send, and neutralise the guards."""
    acks: list[dict] = []
    founder: list[dict] = []

    monkeypatch.setattr(
        leads_api.mailer, "send_contact_acknowledgement", lambda **kw: acks.append(kw)
    )
    monkeypatch.setattr(
        leads_api.mailer, "send_access_request_notification", lambda **kw: founder.append(kw)
    )
    monkeypatch.setattr(leads_api.rate_limit, "check_keyed", lambda *a, **k: None)
    monkeypatch.setattr(leads_api.rate_limit, "client_ip", lambda r: "203.0.113.1")

    class _Row:
        name = "A"
        email = "a@example.com"
        segment = "contact"
        message = "hi"
        source_page = "/contact"

    monkeypatch.setattr(leads_api.leads, "create_access_request", lambda db, **kw: _Row())
    return acks, founder


def _body(**over):
    fields = {
        "name": "A",
        "email": "a@example.com",
        "segment": "contact",
        "message": "I want to withdraw",
        "source_page": "/contact",
        "company_website": "",
        "language": "en",
    }
    fields.update(over)
    return leads_api.RequestAccessBody(**fields)


def _call(body, captured_db=None):
    db = captured_db or type("DB", (), {"commit": lambda self: None})()
    request = type("Req", (), {})()
    return leads_api.request_access(body, request, db)


class TestTheSubmitterIsAcknowledged:
    def test_a_contact_submission_gets_an_acknowledgement(self, captured) -> None:
        acks, _founder = captured
        _call(_body())
        assert len(acks) == 1
        assert acks[0]["to"] == "a@example.com"

    def test_it_comes_back_in_the_language_they_were_reading(self, captured) -> None:
        acks, _founder = captured
        _call(_body(language="it"))
        assert acks[0]["language"] == "it"

    def test_a_missing_language_falls_back_to_english(self, captured) -> None:
        acks, _founder = captured
        _call(_body(language=None))
        assert acks[0]["language"] == "en"

    def test_the_founder_is_still_notified(self, captured) -> None:
        """The acknowledgement is additional to the existing notification, not a
        replacement — the founder still needs to know a message arrived."""
        acks, founder = captured
        _call(_body())
        assert len(acks) == 1 and len(founder) == 1


class TestScope:
    @pytest.mark.parametrize("segment", ["coach", "company"])
    def test_marketing_lead_segments_are_not_acknowledged(self, captured, segment) -> None:
        """Only `contact` is the route the Terms and privacy policy name. The
        others are lead capture, where no such obligation arises."""
        acks, _founder = captured
        _call(_body(segment=segment))
        assert acks == []

    def test_the_waitlist_is_not_acknowledged(self, captured) -> None:
        acks, _founder = captured
        _call(_body(segment="waitlist", name=None, message=None))
        assert acks == []

    def test_a_honeypot_submission_sends_nothing(self, captured) -> None:
        # A bot that auto-fills every field gets no signal and no mail.
        acks, founder = captured
        _call(_body(company_website="http://spam.example"))
        assert acks == [] and founder == []


class TestFailureBehaviour:
    def test_a_mail_failure_does_not_fail_the_submission(self, captured, monkeypatch) -> None:
        """The lead row is the source of truth. Someone withdrawing must not see
        an error because our mail provider is down."""
        _acks, _founder = captured

        def _boom(**_kw):
            raise RuntimeError("resend down")

        monkeypatch.setattr(leads_api.mailer, "send_contact_acknowledgement", _boom)
        assert _call(_body()) == {"ok": True}

    def test_the_failure_is_logged_at_error(self, captured, monkeypatch, caplog) -> None:
        # Unlike the founder notification, which warns: a missed acknowledgement
        # is a compliance gap on a statutory clock, not a lost lead.
        _acks, _founder = captured

        def _boom(**_kw):
            raise RuntimeError("resend down")

        monkeypatch.setattr(leads_api.mailer, "send_contact_acknowledgement", _boom)
        with caplog.at_level("ERROR"):
            _call(_body())
        assert any(r.levelname == "ERROR" for r in caplog.records)
        assert "acknowledgement" in caplog.text.lower()


class TestTheCopySaysWhatTheAnnexRequires:
    def _text(self, lang: str = "en") -> str:
        import app.services.mailer as m

        captured: dict = {}

        def _capture(to, subject, html, text, *, what):
            captured["text"] = text

        original = m._send
        m._send = _capture
        try:
            m.send_contact_acknowledgement(to="a@example.com", language=lang)
        finally:
            m._send = original
        return captured["text"]

    def test_it_acknowledges_receipt_explicitly(self) -> None:
        assert "acknowledgement of receipt" in self._text().lower()

    def test_it_names_withdrawal_so_the_consumer_knows_it_counts(self) -> None:
        assert "withdrawal" in self._text().lower()

    def test_it_also_covers_data_subject_requests(self) -> None:
        # DSARs arrive through the same form and start their own clock.
        assert "personal data" in self._text().lower()

    def test_it_pins_when_receipt_happened(self) -> None:
        # A withdrawal deadline is met by SENDING; our refund clock runs from
        # RECEIPT. Stating the date pins both.
        assert "received" in self._text().lower()

    @pytest.mark.parametrize("lang", ["en", "it", "es", "fr"])
    def test_all_four_languages_render(self, lang: str) -> None:
        assert len(self._text(lang)) > 100

    def test_an_unknown_language_falls_back(self) -> None:
        assert "acknowledgement of receipt" in self._text("de").lower()
