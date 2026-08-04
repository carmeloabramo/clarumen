"""Tests for mock-interview question generation and under-emit detection.

The generate_questions function should:
1. Accept 1-10 questions from the LLM per schema
2. Trim to exactly _QUESTIONS_PER_SESSION (3) if over
3. Raise LLMError (with counts in the message) if under

No DB/TestClient needed: monkeypatch get_prompt, _strategy_context, and call.
"""

from __future__ import annotations

import json
from uuid import uuid4

import pytest

from app.agents import LLMError
from app.agents.interview_mock import _QUESTIONS_PER_SESSION, generate_questions


def _patch(monkeypatch: pytest.MonkeyPatch, reply: str) -> None:
    """Mock get_prompt, _strategy_context, and call to return test payloads."""
    monkeypatch.setattr("app.agents.interview_mock.get_prompt", lambda *a, **k: "dummy prompt")
    monkeypatch.setattr(
        "app.agents.interview_mock._strategy_context", lambda *a, **k: "dummy context"
    )
    monkeypatch.setattr("app.agents.interview_mock.call", lambda *a, **k: reply)


class TestGenerateQuestions:
    def test_under_emit_raises_llm_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """When model returns fewer than _QUESTIONS_PER_SESSION, raise LLMError."""
        payload = json.dumps({"questions": ["only one"]})
        _patch(monkeypatch, payload)

        with pytest.raises(LLMError) as exc_info:
            generate_questions(None, uuid4(), "jd text", "summary")

        error_msg = str(exc_info.value)
        assert "expected 3" in error_msg
        assert "got 1" in error_msg
        assert "refusing to duplicate" in error_msg

    def test_exact_count_returns_unchanged(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """When model returns exactly _QUESTIONS_PER_SESSION, return unchanged."""
        questions_list = ["question one", "question two", "question three"]
        payload = json.dumps({"questions": questions_list})
        _patch(monkeypatch, payload)

        result = generate_questions(None, uuid4(), "jd text", "summary")

        assert result == questions_list
        assert len(result) == _QUESTIONS_PER_SESSION

    def test_over_emit_trims_to_expected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """When model returns more than _QUESTIONS_PER_SESSION, trim to count."""
        questions_list = ["q1", "q2", "q3", "q4", "q5"]
        payload = json.dumps({"questions": questions_list})
        _patch(monkeypatch, payload)

        result = generate_questions(None, uuid4(), "jd text", "summary")

        assert result == ["q1", "q2", "q3"]
        assert len(result) == _QUESTIONS_PER_SESSION
