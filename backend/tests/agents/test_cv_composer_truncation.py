"""Tests for the cv_composer truncation guard (Task 0.7).

cv_composer persists whatever `call()` returns into MasterCV.content_md — a
response cut off mid-generation is a syntactically-plausible but
semantically broken partial CV, and silently persisting it is worse than
failing loud. This pins two things:

1. `call()`'s `meta` out-param surfaces `stop_reason` to the caller (same
   side-channel-dict shape `call_stream` already uses for the same purpose).
2. `compose_master_cv` reads it and raises `LLMError` instead of returning
   truncated markdown; a normal `end_turn` completion still returns fine.

No TestClient/db fixtures exist for this layer — monkeypatch style, mirroring
`tests/agents/test_enrich_parse.py`. `db` is a bare MagicMock: role_ids=[],
achievement_ids_by_role={}, and a non-empty positioning_override keep
`compose_master_cv` off every `db.execute(...)` branch, and `get_prompt` /
`_strategy_context` / `_account_cv_language` / `call` / `apply_profile_header`
are monkeypatched directly, so no real DB or LLM call happens.
"""
from __future__ import annotations

from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.agents import LLMError
from app.agents.cv_composer import compose_master_cv

_COMPOSED_MD = "# Composed CV\n\nSome content."


def _patch_common(monkeypatch: pytest.MonkeyPatch, *, stop_reason: str, captured: dict) -> None:
    monkeypatch.setattr("app.agents.cv_composer.get_prompt", lambda *a, **k: "dummy prompt")
    monkeypatch.setattr("app.agents.cv_composer._strategy_context", lambda *a, **k: "dummy context")
    monkeypatch.setattr("app.agents.cv_composer._account_cv_language", lambda *a, **k: "en")
    monkeypatch.setattr("app.agents.cv_composer.apply_profile_header", lambda md, account: md)

    def fake_call(*args, **kwargs):
        captured["kwargs"] = kwargs
        # Mimic the real out-param contract: `call()` populates `meta` in
        # place, just before returning, on the success path.
        meta = kwargs.get("meta")
        if meta is not None:
            meta["stop_reason"] = stop_reason
            meta["truncated"] = stop_reason == "max_tokens"
            meta["out_tokens"] = 9000 if stop_reason == "max_tokens" else 400
            meta["max_tokens"] = kwargs.get("max_tokens")
        return _COMPOSED_MD

    monkeypatch.setattr("app.agents.cv_composer.call", fake_call)


def _compose(**overrides):
    kwargs = dict(
        db=MagicMock(),
        account_id=uuid4(),
        role_ids=[],
        achievement_ids_by_role={},
        target_audience=None,
        positioning_override="Lead with measurable impact.",
    )
    kwargs.update(overrides)
    return compose_master_cv(kwargs.pop("db"), kwargs.pop("account_id"), **kwargs)


class TestTruncationGuard:
    def test_max_tokens_stop_reason_raises_llmerror(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured: dict = {}
        _patch_common(monkeypatch, stop_reason="max_tokens", captured=captured)

        with pytest.raises(LLMError, match="truncated"):
            _compose()

    def test_end_turn_stop_reason_returns_markdown(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured: dict = {}
        _patch_common(monkeypatch, stop_reason="end_turn", captured=captured)

        result = _compose()

        assert result == _COMPOSED_MD


class TestMaxTokensBudget:
    def test_passes_max_tokens_9000(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured: dict = {}
        _patch_common(monkeypatch, stop_reason="end_turn", captured=captured)

        _compose()

        assert captured["kwargs"]["max_tokens"] == 9000
