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
    monkeypatch.setattr("app.agents.enrich.call", lambda *a, **k: reply)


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
        with pytest.raises(LLMError, match="non-JSON"):
            extract_career_base_from_md(None, uuid4(), "irrelevant")
