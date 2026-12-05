"""Unit tests for the coach distress gate (pre-launch safety hardening).

Covers the shared `_detect_distress` helper (widened lookback + empty-turn
short-circuit) and the synthesis-path gate that previously did not exist —
a user who escalated then hit "Synthesize" used to get a directions payload
instead of a crisis handoff.
"""
from __future__ import annotations

from uuid import uuid4

import app.agents.coach as coach


def test_detect_distress_uses_last_8_user_turns(monkeypatch) -> None:
    captured: dict = {}

    def fake_check(text, db=None, **_kw):
        captured["text"] = text
        return False

    monkeypatch.setattr(coach, "check_distress", fake_check)

    msgs: list[dict] = []
    for i in range(10):
        msgs.append({"role": "user", "content": f"userturn{i}"})
        msgs.append({"role": "assistant", "content": f"asst{i}"})

    assert coach._detect_distress(db=object(), messages=msgs) is False
    # 10 user turns -> only the last 8 (userturn2..userturn9) reach the classifier.
    assert "userturn9" in captured["text"]
    assert "userturn2" in captured["text"]
    assert "userturn1" not in captured["text"]
    assert "userturn0" not in captured["text"]


def test_detect_distress_skips_classifier_when_no_user_turns(monkeypatch) -> None:
    calls = {"n": 0}

    def fake_check(text, db=None, **_kw):
        calls["n"] += 1
        return True

    monkeypatch.setattr(coach, "check_distress", fake_check)
    # Assistant-only history -> empty input -> no classifier call, returns False.
    result = coach._detect_distress(
        db=object(), messages=[{"role": "assistant", "content": "hi"}]
    )
    assert result is False
    assert calls["n"] == 0


def test_synthesize_short_circuits_to_crisis_on_distress(monkeypatch) -> None:
    monkeypatch.setattr(coach, "check_distress", lambda text, db=None, **_kw: True)
    monkeypatch.setattr(coach, "_account_interface_language", lambda db, aid: "en")
    # 0192/crisis-localization: the crisis path also resolves the account's
    # location for a national helpline. These tests pass a dummy `db`, so stub
    # it alongside the language lookup rather than teaching the dummy `.get`.
    monkeypatch.setattr(coach, "_account_location", lambda db, aid: None)

    def boom(*a, **k):
        raise AssertionError("LLM call must not run when distress is detected")

    monkeypatch.setattr(coach, "call", boom)

    out = coach.coach_synthesize(
        db=object(), account_id=uuid4(), messages=[{"role": "user", "content": "x"}]
    )
    assert out["error"] == "distress_detected"
    assert out["message"]  # carries the localized crisis handoff text


def test_synthesize_proceeds_when_no_distress(monkeypatch) -> None:
    monkeypatch.setattr(coach, "check_distress", lambda text, db=None, **_kw: False)
    monkeypatch.setattr(coach, "_account_interface_language", lambda db, aid: "en")
    # 0192/crisis-localization: the crisis path also resolves the account's
    # location for a national helpline. These tests pass a dummy `db`, so stub
    # it alongside the language lookup rather than teaching the dummy `.get`.
    monkeypatch.setattr(coach, "_account_location", lambda db, aid: None)
    monkeypatch.setattr(coach, "_build_system", lambda *a, **k: [])
    monkeypatch.setattr(
        coach, "_synthesis_trigger_message", lambda db, aid, kind: "trigger"
    )
    monkeypatch.setattr(coach, "call", lambda *a, **k: '{"directions": []}')

    out = coach.coach_synthesize(
        db=object(), account_id=uuid4(), messages=[{"role": "user", "content": "x"}]
    )
    assert "error" not in out
    assert out == {"directions": []}
