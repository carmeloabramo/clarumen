"""Schema + behaviour guards for the public /leads/request-access endpoint.

The route is unauthenticated, so the spam guards (honeypot + two-bucket rate
limit) and the best-effort-email-but-always-persist contract are load-bearing.
Covered without a live DB by driving the handler with fakes (the suite's
convention — see tests/conftest.py).
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.leads import RequestAccessBody, request_access
from app.services import mailer, rate_limit

# ── schema ────────────────────────────────────────────────────────────────────


def test_body_accepts_valid_segments() -> None:
    assert RequestAccessBody(name="A", email="a@b.com", segment="coach").segment == "coach"
    assert RequestAccessBody(name="A", email="a@b.com", segment="company").segment == "company"
    # 'contact' added with the public /contact form (migration 0178).
    assert RequestAccessBody(name="A", email="a@b.com", segment="contact").segment == "contact"
    # 'waitlist' added with the homepage waitlist form (migration 0185) — the
    # only segment where `name` is not required.
    assert RequestAccessBody(email="a@b.com", segment="waitlist").segment == "waitlist"


def test_body_rejects_unknown_segment() -> None:
    with pytest.raises(ValidationError):
        RequestAccessBody(name="A", email="a@b.com", segment="recruiter")


def test_body_requires_name_unless_waitlist() -> None:
    with pytest.raises(ValidationError):
        RequestAccessBody(email="a@b.com", segment="coach")
    with pytest.raises(ValidationError):
        RequestAccessBody(name="   ", email="a@b.com", segment="company")
    # Waitlist is exempt — omitted or blank name is fine.
    assert RequestAccessBody(email="a@b.com", segment="waitlist").name is None
    assert RequestAccessBody(name="  ", email="a@b.com", segment="waitlist").name == "  "


def test_body_rejects_bad_email_and_overlong_fields() -> None:
    with pytest.raises(ValidationError):
        RequestAccessBody(name="A", email="not-an-email", segment="coach")
    with pytest.raises(ValidationError):
        RequestAccessBody(name="x" * 201, email="a@b.com", segment="coach")
    with pytest.raises(ValidationError):
        RequestAccessBody(name="A", email="a@b.com", segment="coach", message="m" * 2001)


def test_honeypot_field_defaults_empty() -> None:
    assert RequestAccessBody(name="A", email="a@b.com", segment="coach").company_website == ""


# ── handler behaviour ─────────────────────────────────────────────────────────


class _FakeReq:
    headers = {"x-forwarded-for": "203.0.113.7"}

    class client:  # noqa: N801 — mimics starlette Request.client.host
        host = "203.0.113.7"


class _RecordingDB:
    def __init__(self) -> None:
        self.added: list = []
        self.flushed = False
        self.committed = False

    def add(self, obj) -> None:  # noqa: ANN001
        self.added.append(obj)

    def flush(self) -> None:
        self.flushed = True

    def commit(self) -> None:
        self.committed = True


class _ExplodingDB:
    """Any DB touch fails the test — proves the honeypot short-circuits."""

    def __getattr__(self, name):  # noqa: ANN001
        raise AssertionError(f"db.{name} must not be touched on honeypot")


def test_honeypot_returns_ok_without_writing(monkeypatch) -> None:
    # If the honeypot path touched the rate limiter or DB the fakes would blow up.
    monkeypatch.setattr(rate_limit, "check_keyed", lambda *a, **k: pytest.fail("rate-limited"))
    body = RequestAccessBody(
        name="Bot", email="bot@spam.com", segment="coach", company_website="http://spam"
    )
    assert request_access(body, _FakeReq(), _ExplodingDB()) == {"ok": True}


def test_waitlist_happy_path_persists_without_name(monkeypatch) -> None:
    monkeypatch.setattr(rate_limit, "check_keyed", lambda *a, **k: None)
    sent: list = []
    monkeypatch.setattr(
        mailer, "send_access_request_notification", lambda **kw: sent.append(kw)
    )
    db = _RecordingDB()
    body = RequestAccessBody(email="visitor@example.com", segment="waitlist", source_page="landing")
    assert request_access(body, _FakeReq(), db) == {"ok": True}
    assert db.committed and len(db.added) == 1
    assert db.added[0].segment == "waitlist"
    assert sent and sent[0]["segment"] == "waitlist" and sent[0]["name"] is None


def test_happy_path_persists_and_notifies(monkeypatch) -> None:
    monkeypatch.setattr(rate_limit, "check_keyed", lambda *a, **k: None)
    sent: list = []
    monkeypatch.setattr(
        mailer, "send_access_request_notification", lambda **kw: sent.append(kw)
    )
    db = _RecordingDB()
    body = RequestAccessBody(
        name="Alice", email="alice@example.com", segment="coach", source_page="for-coaches"
    )
    assert request_access(body, _FakeReq(), db) == {"ok": True}
    assert db.committed and len(db.added) == 1
    assert db.added[0].segment == "coach"
    assert sent and sent[0]["segment"] == "coach" and sent[0]["email"] == "alice@example.com"


def test_email_failure_still_succeeds(monkeypatch) -> None:
    monkeypatch.setattr(rate_limit, "check_keyed", lambda *a, **k: None)

    def _boom(**_kw):
        raise RuntimeError("resend down")

    monkeypatch.setattr(mailer, "send_access_request_notification", _boom)
    db = _RecordingDB()
    body = RequestAccessBody(name="Alice", email="alice@example.com", segment="company")
    # The lead row is the source of truth: a mail outage must not fail the request.
    assert request_access(body, _FakeReq(), db) == {"ok": True}
    assert db.committed and len(db.added) == 1


def test_rate_limit_raises(monkeypatch) -> None:
    def _trip(*_a, **_k):
        raise HTTPException(status_code=429, detail="slow down")

    monkeypatch.setattr(rate_limit, "check_keyed", _trip)
    body = RequestAccessBody(name="Alice", email="alice@example.com", segment="coach")
    with pytest.raises(HTTPException) as exc:
        request_access(body, _FakeReq(), _RecordingDB())
    assert exc.value.status_code == 429


def test_notification_escapes_html_in_free_text(monkeypatch) -> None:
    # Free-text fields reach the founder's HTML mail client — must be escaped.
    monkeypatch.setattr(mailer.settings, "founder_email", "founder@example.com")
    captured: dict = {}
    monkeypatch.setattr(
        mailer,
        "_send",
        lambda to, subject, html, text, *, what: captured.update(html=html, text=text),
    )
    mailer.send_access_request_notification(
        name="<script>alert(1)</script>",
        email="a@b.com",
        segment="coach",
        message="<img src=x onerror=hack()>",
        source_page="for-coaches",
    )
    assert "<script>" not in captured["html"]
    assert "&lt;script&gt;" in captured["html"]
    assert "<img" not in captured["html"]
