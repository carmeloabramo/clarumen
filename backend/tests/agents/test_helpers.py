"""Unit tests for pure helpers in app.agents.__init__.

These cover the parts that don't need a DB or the Anthropic API:
- JSON extraction from model output (bare, fenced, garbage)
- Language directive formatting
- API key / model env-var resolution
"""

from __future__ import annotations

import os

import pytest

from app.agents import (
    LLMError,
    _api_key,
    _default_model,
    _extract_json,
    _language_directive,
)


class TestExtractJson:
    def test_bare_object(self) -> None:
        assert _extract_json('{"a": 1, "b": "x"}') == {"a": 1, "b": "x"}

    def test_fenced_with_json_tag(self) -> None:
        text = '```json\n{"a": 1}\n```'
        assert _extract_json(text) == {"a": 1}

    def test_fenced_without_tag(self) -> None:
        text = '```\n{"a": 1}\n```'
        assert _extract_json(text) == {"a": 1}

    def test_surrounded_by_prose(self) -> None:
        text = 'Here is the result:\n{"answer": 42}\nLet me know if that helps.'
        assert _extract_json(text) == {"answer": 42}

    def test_no_object_raises(self) -> None:
        with pytest.raises(LLMError, match="No JSON object"):
            _extract_json("just some prose, no braces here")

    def test_malformed_json_raises(self) -> None:
        with pytest.raises(LLMError, match="Invalid JSON"):
            _extract_json("{not valid json at all}")


class TestLanguageDirective:
    def test_none_for_english(self) -> None:
        assert _language_directive("en") is None

    def test_none_for_empty(self) -> None:
        assert _language_directive("") is None
        assert _language_directive(None) is None

    def test_italian_directive_mentions_italian(self) -> None:
        directive = _language_directive("it")
        assert directive is not None
        assert "Italian" in directive
        assert "JSON keys" in directive  # preserves the structure-preservation clause

    def test_unknown_code_falls_back_to_code(self) -> None:
        # The function should use the raw code if not in the language map.
        directive = _language_directive("xx")
        assert directive is not None
        assert "xx" in directive


class TestApiKey:
    def test_returns_key_when_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-real-key")
        assert _api_key() == "sk-test-real-key"

    def test_raises_when_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("ANTHROPIC_API_KEY", "")
        with pytest.raises(LLMError, match="not configured"):
            _api_key()


class TestDefaultModel:
    def test_uses_env_when_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("LLM_MODEL", "claude-sonnet-4-6")
        assert _default_model() == "claude-sonnet-4-6"

    def test_default_when_unset(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("LLM_MODEL", raising=False)
        assert _default_model() == "claude-opus-4-7"
