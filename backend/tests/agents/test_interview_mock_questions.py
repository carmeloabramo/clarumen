"""Tests for mock-interview question generation and under-emit detection.

The generate_questions function should:
1. Accept 1-10 questions from the LLM per schema
2. Trim to exactly _QUESTIONS_PER_SESSION (3) if over
3. Raise LLMError (with counts in the message) if under

No DB/TestClient needed: monkeypatch get_prompt, _strategy_context, and
`app.agents.call` (which `call_json` uses, so its retry runs too).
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
    monkeypatch.setattr("app.agents.call", lambda *a, **k: reply)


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


class TestFeedbackLanguage:
    """generate_feedback adds the interface-language directive (keeping
    `narrative` in the answer's language); generate_questions does not, because
    questions follow the job ad's language."""

    def _capture(self, monkeypatch: pytest.MonkeyPatch, lang: str | None, reply: str) -> dict:
        seen: dict = {}
        monkeypatch.setattr("app.agents.interview_mock.get_prompt", lambda *a, **k: "p")
        monkeypatch.setattr("app.agents.interview_mock._strategy_context", lambda *a, **k: "ctx")
        monkeypatch.setattr(
            "app.agents.interview_mock._account_interface_language", lambda *a, **k: lang
        )

        def fake_call(*a, **k):
            seen["system"] = k["system_blocks"]
            return reply

        monkeypatch.setattr("app.agents.call", fake_call)
        return seen

    def test_feedback_gets_directive_for_italian_ui(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from app.agents.interview_mock import generate_feedback

        seen = self._capture(monkeypatch, "it", json.dumps({"score": 3}))
        generate_feedback(None, uuid4(), "jd", "q?", "answer")
        texts = [b["text"] for b in seen["system"]]
        assert len(texts) == 3
        assert "Italian" in texts[2]
        assert "`narrative`" in texts[2]

    def test_feedback_no_directive_for_english_ui(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from app.agents.interview_mock import generate_feedback

        seen = self._capture(monkeypatch, "en", json.dumps({"score": 3}))
        generate_feedback(None, uuid4(), "jd", "q?", "answer")
        assert len(seen["system"]) == 2

    def test_questions_never_get_directive(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen = self._capture(monkeypatch, "it", json.dumps({"questions": ["a?", "b?", "c?"]}))
        generate_questions(None, uuid4(), "jd", "summary")
        assert len(seen["system"]) == 2


class TestJsonRetry:
    """Both calls go through call_json: one retry on unparseable JSON, none
    on a reply cut off at max_tokens."""

    def _setup(self, monkeypatch: pytest.MonkeyPatch, replies: list[str], truncated=False):
        calls: list[dict] = []
        monkeypatch.setattr("app.agents.interview_mock.get_prompt", lambda *a, **k: "p")
        monkeypatch.setattr("app.agents.interview_mock._strategy_context", lambda *a, **k: "ctx")
        monkeypatch.setattr(
            "app.agents.interview_mock._account_interface_language", lambda *a, **k: "en"
        )

        def fake_call(*a, **k):
            calls.append(k)
            if truncated and k.get("meta") is not None:
                k["meta"]["truncated"] = True
            return replies[len(calls) - 1]

        monkeypatch.setattr("app.agents.call", fake_call)
        return calls

    def test_questions_retry_after_missing_brace(self, monkeypatch: pytest.MonkeyPatch) -> None:
        good = json.dumps({"questions": ["a?", "b?", "c?"]})
        calls = self._setup(monkeypatch, ['{"questions": ["a?", "b?", "c?"]', good])
        assert generate_questions(None, uuid4(), "jd", "summary") == ["a?", "b?", "c?"]
        assert len(calls) == 2
        assert "valid JSON" in calls[1]["user_text"]

    def test_feedback_uses_larger_budget(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from app.agents.interview_mock import FEEDBACK_MAX_TOKENS, generate_feedback

        calls = self._setup(monkeypatch, [json.dumps({"score": 4})])
        assert generate_feedback(None, uuid4(), "jd", "q?", "a")["score"] == 4
        assert calls[0]["max_tokens"] == FEEDBACK_MAX_TOKENS == 1200

    def test_feedback_cut_off_is_not_retried(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from app.agents.interview_mock import generate_feedback

        calls = self._setup(monkeypatch, ['{"score": 4, "gaps": ["x'], truncated=True)
        with pytest.raises(LLMError):
            generate_feedback(None, uuid4(), "jd", "q?", "a")
        assert len(calls) == 1
