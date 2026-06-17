"""Unit tests for the new-device sign-in notice.

Covers the two pieces that don't need a live DB:
  - mailer.send_new_device_login content + language selection (via a captured
    _send), and
  - auth._is_new_device branching (ua-None short-circuit + seen/unseen).
"""
from __future__ import annotations

from uuid import uuid4

from app.services import mailer


def test_new_device_email_builds_localized_content(monkeypatch) -> None:
    captured: dict = {}

    def _fake_send(to, subject, html, text, *, what):
        captured.update(to=to, subject=subject, html=html, text=text, what=what)

    monkeypatch.setattr(mailer, "_send", _fake_send)

    mailer.send_new_device_login(
        "user@example.test", device="Mozilla/5.0 Firefox", when="2026-06-17 08:00 UTC",
        language="it",
    )

    assert captured["to"] == "user@example.test"
    assert captured["what"] == "new-device-login"
    # Italian subject selected.
    assert captured["subject"] == "Nuovo accesso al tuo account Clarumen"
    # Device + time surfaced in the body.
    assert "Mozilla/5.0 Firefox" in captured["text"]
    assert "2026-06-17 08:00 UTC" in captured["text"]


def test_new_device_email_falls_back_to_english_for_unknown_language(monkeypatch) -> None:
    captured: dict = {}
    monkeypatch.setattr(
        mailer, "_send", lambda *a, **k: captured.update(subject=a[1])
    )
    mailer.send_new_device_login(
        "user@example.test", device=None, when="now", language="de"
    )
    assert captured["subject"] == "New sign-in to your Clarumen account"


def test_all_supported_languages_have_new_device_strings() -> None:
    for lang in mailer.SUPPORTED_LANGUAGES:
        assert lang in mailer._NEW_DEVICE_LOGIN


def test_is_new_device_short_circuits_without_ua() -> None:
    from app.api.auth import _is_new_device

    # ua None/empty => can't fingerprint => not treated as a new device,
    # so no query is issued (passing None as db proves the short-circuit).
    assert _is_new_device(None, uuid4(), uuid4(), None) is False
    assert _is_new_device(None, uuid4(), uuid4(), "") is False


def test_is_new_device_reads_existence_query() -> None:
    from app.api.auth import _is_new_device

    class _Result:
        def __init__(self, val):
            self._val = val

        def scalar(self):
            return self._val

    class _DB:
        def __init__(self, seen):
            self._seen = seen

        def execute(self, *_a, **_k):
            return _Result(self._seen)

    # A prior session with this UA exists => not a new device.
    assert _is_new_device(_DB(True), uuid4(), uuid4(), "UA") is False
    # No prior session with this UA => new device.
    assert _is_new_device(_DB(False), uuid4(), uuid4(), "UA") is True
