"""Tests for JSON parse robustness in app.agents.enrich.

Anthropic models routinely emit raw newlines inside long markdown-typed
string fields instead of escaping them as the two-char ``\\n`` sequence.
Strict JSON (RFC 8259) rejects those; ``json.loads(text, strict=False)``
accepts them. See docs/05-agents.md convention #1.

No DB/TestClient infra needed: `app.agents.enrich.get_prompt` and
`app.agents.enrich.call` are monkeypatched directly, so `db=None` and a
throwaway `account_id` are enough to exercise the parsing path.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.agents import LLMError
from app.agents.enrich import (
    extract_achievements_from_md,
    extract_career_base_from_md,
    extract_linkedin_from_md,
)

# Raw (unescaped) newline embedded inside a JSON string value, wrapped in a
# ```json fence — the shape a real LLM reply takes when it doesn't escape
# newlines inside markdown-typed fields.
RAW_LINKEDIN = '```json\n{"headline": "line one\nline two"}\n```'
RAW_ACHIEVEMENTS = '```json\n[{"description": "line one\nline two"}]\n```'
RAW_CAREER_BASE = (
    '```json\n'
    '{"contact": {}, "roles": [{"summary": "line one\nline two"}], '
    '"education": [], "credentials": []}\n'
    '```'
)


def _patch(monkeypatch: pytest.MonkeyPatch, reply: str) -> None:
    monkeypatch.setattr("app.agents.enrich.get_prompt", lambda *a, **k: "dummy prompt")
    # The extractors go through `call_json`, which calls `app.agents.call`.
    monkeypatch.setattr("app.agents.call", lambda *a, **k: reply)


class TestExtractLinkedinFromMd:
    def test_tolerates_control_chars(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch(monkeypatch, RAW_LINKEDIN)
        data = extract_linkedin_from_md(None, uuid4(), "irrelevant")
        assert isinstance(data, dict)
        assert data["headline"] == "line one\nline two"


class TestExtractAchievementsFromMd:
    def test_tolerates_control_chars(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch(monkeypatch, RAW_ACHIEVEMENTS)
        data = extract_achievements_from_md(None, uuid4(), "irrelevant")
        assert isinstance(data, list)
        assert data[0]["description"] == "line one\nline two"


class TestExtractCareerBaseFromMd:
    def test_tolerates_control_chars(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch(monkeypatch, RAW_CAREER_BASE)
        data = extract_career_base_from_md(None, uuid4(), "irrelevant")
        assert isinstance(data, dict)
        assert set(data.keys()) == {"contact", "roles", "education", "credentials"}
        assert data["roles"][0]["summary"] == "line one\nline two"


class TestNonJsonStillRaises:
    def test_non_json_text_raises_llm_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch(monkeypatch, "this is not json at all")
        with pytest.raises(LLMError):
            extract_career_base_from_md(None, uuid4(), "irrelevant")


class TestCleanCareerBaseLanguageDirective:
    def test_italian_language_adds_directive_block(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from app.agents.enrich import clean_career_base

        captured_system_blocks = []

        def mock_get_prompt(*a, **k):
            return "dummy prompt"

        def mock_call(*a, **k):
            captured_system_blocks.append(k.get("system_blocks", []))
            return "cleaned md"

        def mock_account_interface_language(*a, **k):
            return "it"

        monkeypatch.setattr("app.agents.enrich.get_prompt", mock_get_prompt)
        monkeypatch.setattr("app.agents.enrich.call", mock_call)
        monkeypatch.setattr(
            "app.agents.enrich._account_interface_language", mock_account_interface_language
        )

        result = clean_career_base(None, uuid4(), "raw")

        assert result == "cleaned md"
        assert len(captured_system_blocks) == 1
        system_blocks = captured_system_blocks[0]
        assert len(system_blocks) == 2, f"Expected 2 system blocks, got {len(system_blocks)}"
        last_block = system_blocks[-1]
        assert "Respond in Italian" in last_block["text"]

    def test_english_language_no_directive_block(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from app.agents.enrich import clean_career_base

        captured_system_blocks = []

        def mock_get_prompt(*a, **k):
            return "dummy prompt"

        def mock_call(*a, **k):
            captured_system_blocks.append(k.get("system_blocks", []))
            return "cleaned md"

        def mock_account_interface_language(*a, **k):
            return "en"

        monkeypatch.setattr("app.agents.enrich.get_prompt", mock_get_prompt)
        monkeypatch.setattr("app.agents.enrich.call", mock_call)
        monkeypatch.setattr(
            "app.agents.enrich._account_interface_language", mock_account_interface_language
        )

        result = clean_career_base(None, uuid4(), "raw")

        assert result == "cleaned md"
        assert len(captured_system_blocks) == 1
        system_blocks = captured_system_blocks[0]
        assert (
            len(system_blocks) == 1
        ), f"Expected 1 system block for English, got {len(system_blocks)}"
