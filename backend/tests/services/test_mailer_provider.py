"""Mail provider selection — Resend vs AWS SES.

The move to SES is a security change, not a vendor preference: Resend stores
full message content in the US, and a magic-link body is a live bearer
credential (verified 2026-09-23 against its API). These tests pin the two
properties that make SES worth the swap:

1. the SES call sends Simple content, so no MIME/raw path sneaks in, and
2. no ConfigurationSetName is attached unless one is configured — an
   archiving configuration set would put message bodies back at rest and
   undo the whole point.
"""

import pytest

from app.config import settings
from app.services import mailer


class _FakeSES:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def send_email(self, **kwargs):
        self.calls.append(kwargs)
        return {"MessageId": "ses-message-id"}


@pytest.fixture
def ses(monkeypatch) -> _FakeSES:
    client = _FakeSES()
    monkeypatch.setattr(settings, "mail_provider", "ses")
    monkeypatch.setattr(settings, "ses_access_key_id", "test-key")
    monkeypatch.setattr(settings, "ses_configuration_set", "")
    monkeypatch.setattr(mailer, "_ses_client", lambda: client)
    return client


def test_ses_send_uses_simple_content_and_both_bodies(ses) -> None:
    mailer._send("user@example.com", "Subject", "<p>html</p>", "text", what="test")

    (call,) = ses.calls
    assert call["FromEmailAddress"] == settings.mail_from
    assert call["Destination"] == {"ToAddresses": ["user@example.com"]}
    simple = call["Content"]["Simple"]
    assert simple["Subject"]["Data"] == "Subject"
    assert simple["Body"]["Html"]["Data"] == "<p>html</p>"
    assert simple["Body"]["Text"]["Data"] == "text"


def test_ses_send_attaches_no_configuration_set_by_default(ses) -> None:
    mailer._send("user@example.com", "Subject", "<p>html</p>", "text", what="test")

    (call,) = ses.calls
    assert "ConfigurationSetName" not in call, (
        "An unconfigured send must attach no configuration set — one with "
        "archiving enabled would store message bodies at rest again."
    )


def test_ses_send_attaches_configuration_set_when_configured(ses, monkeypatch) -> None:
    monkeypatch.setattr(settings, "ses_configuration_set", "clarumen-events")

    mailer._send("user@example.com", "Subject", "<p>html</p>", "text", what="test")

    (call,) = ses.calls
    assert call["ConfigurationSetName"] == "clarumen-events"


def test_magic_link_goes_through_the_same_provider(ses) -> None:
    mailer.send_magic_link("user@example.com", "tok", "https://clarumen.com", "en")

    (call,) = ses.calls
    body = call["Content"]["Simple"]["Body"]
    assert "https://clarumen.com/verify?token=tok" in body["Text"]["Data"]
    assert call["Content"]["Simple"]["Subject"]["Data"] == "Your sign-in link"


def test_resend_stays_the_default_path(monkeypatch) -> None:
    posted: list[dict] = []

    class _Resp:
        def raise_for_status(self) -> None: ...

        def json(self) -> dict:
            return {"id": "resend-id"}

    def _fake_post(url, **kwargs):
        posted.append({"url": url, **kwargs})
        return _Resp()

    monkeypatch.setattr(settings, "mail_provider", "resend")
    monkeypatch.setattr(settings, "resend_api_key", "test-key")
    monkeypatch.setattr(mailer.httpx, "post", _fake_post)

    mailer._send("user@example.com", "Subject", "<p>html</p>", "text", what="test")

    (call,) = posted
    assert call["url"] == mailer._RESEND_URL
    assert call["json"]["to"] == ["user@example.com"]


def test_unconfigured_provider_suppresses_the_send(monkeypatch) -> None:
    """Local dev with no secrets must not raise — it logs and moves on."""
    monkeypatch.setattr(settings, "mail_provider", "ses")
    monkeypatch.setattr(settings, "ses_access_key_id", "")
    monkeypatch.setattr(settings, "aws_access_key_id", "")

    def _boom():  # pragma: no cover - must never be reached
        raise AssertionError("no client should be built when unconfigured")

    monkeypatch.setattr(mailer, "_ses_client", _boom)

    mailer._send("user@example.com", "Subject", "<p>html</p>", "text", what="test")
