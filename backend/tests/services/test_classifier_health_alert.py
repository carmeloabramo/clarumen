"""Fail-open alert on the guardrail classifiers (services/classifier_health)."""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.agents import safety
from app.services import classifier_health as ch


@pytest.fixture(autouse=True)
def _reset(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    monkeypatch.setattr(ch, "_recent", {})
    monkeypatch.setattr(ch, "_last_alert", {})
    monkeypatch.setattr(ch, "_counts", {"safety_distress": 0, "topic_classifier": 0})
    sent = MagicMock()
    monkeypatch.setattr(ch, "_send_alert", sent)
    return sent


def test_alerts_once_threshold_is_reached_inside_the_window() -> None:
    n = ch.ALERT_THRESHOLD
    fired = [ch.record_fail_open("safety_distress", now=float(i)) for i in range(n)]
    assert fired == [False] * (n - 1) + [True]


def test_failures_spread_beyond_the_window_do_not_alert() -> None:
    step = ch.ALERT_WINDOW_S / (ch.ALERT_THRESHOLD - 1) + 1
    fired = [
        ch.record_fail_open("topic_classifier", now=i * step)
        for i in range(ch.ALERT_THRESHOLD * 2)
    ]
    assert not any(fired)


def test_cooldown_suppresses_repeat_alerts() -> None:
    for i in range(ch.ALERT_THRESHOLD):
        ch.record_fail_open("safety_distress", now=float(i))
    n = ch.ALERT_THRESHOLD
    later = [ch.record_fail_open("safety_distress", now=100.0 + i) for i in range(n)]
    assert not any(later)
    after_cooldown = ch.ALERT_COOLDOWN_S + 200.0
    again = [ch.record_fail_open("safety_distress", now=after_cooldown + i) for i in range(n)]
    assert any(again)


def test_counter_still_counts() -> None:
    ch.record_fail_open("safety_distress", now=0.0)
    assert ch.snapshot()["safety_distress"] == 1


def test_keyword_backstop_decides_without_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock(side_effect=AssertionError("model must not be called"))
    monkeypatch.setattr(safety, "make_sync_client", client)
    monkeypatch.setattr(safety, "llm_configured", lambda: True)
    assert safety.check_distress("Voglio uccidermi") is True


def test_classifier_outage_still_flags_explicit_wording(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(safety, "llm_configured", lambda: False)
    assert safety.check_distress("I want to kill myself") is True
    assert safety.check_distress("This job search is killing me") is False


def test_classifier_failure_fails_open_for_subtle_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(safety, "llm_configured", lambda: True)
    monkeypatch.setattr(safety, "_resolve_system", lambda db: "x")
    monkeypatch.setattr(safety, "make_sync_client", MagicMock(side_effect=TimeoutError()))
    assert safety.check_distress("I feel a bit low today") is False
    assert ch.snapshot()["safety_distress"] == 1
