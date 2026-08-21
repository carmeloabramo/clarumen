"""Truncation guards for the three prose-returning agents.

Companion to `test_cv_composer_truncation.py`, which pinned the same contract
for `cv_composer`. The audit that produced this file (roadmap §4, "max_tokens
audit") found the roadmap's framing inverted: it asked for a guard on the
*JSON-extracting* agents, but those fail loud already — a response cut off
mid-object leaves an unclosed brace and `_extract_json` raises. The agents
that corrupt silently are the ones returning prose, where a truncated
document is a perfectly valid string:

  - `cover_letter`   (4000) — rendered to DOCX and sent to an employer
  - `career_brief`   (4000) — persisted and rendered to PDF
  - `enrich_clean`   (6000) — becomes the Career Base that `_strategy_context`
                              feeds to every other agent

`TestJsonAgentsNeedNoGuard` at the bottom pins the assumption that scoped the
change, so a future parser that starts salvaging partial objects fails here
rather than quietly removing the safety net the JSON agents depend on.

Monkeypatch style, no DB or LLM — same as the cv_composer file.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.agents import LLMError, _extract_json
from app.agents.career_brief import compose_career_brief
from app.agents.cover_letter import write_cover_letter
from app.agents.enrich import clean_career_base

_OUTPUT = "# Document\n\nBody text."


def _fake_call(captured: dict, stop_reason: str):
    """Mimics `call()`'s out-param contract: populate `meta` in place just
    before returning on the success path."""

    def fake_call(*args, **kwargs):
        captured["kwargs"] = kwargs
        meta = kwargs.get("meta")
        if meta is not None:
            meta["stop_reason"] = stop_reason
            meta["truncated"] = stop_reason == "max_tokens"
            meta["out_tokens"] = kwargs.get("max_tokens") if stop_reason == "max_tokens" else 400
            meta["max_tokens"] = kwargs.get("max_tokens")
        return _OUTPUT

    return fake_call


def _invoke_cover_letter(monkeypatch, captured, stop_reason):
    m = "app.agents.cover_letter"
    monkeypatch.setattr(f"{m}.get_prompt", lambda *a, **k: "dummy prompt")
    monkeypatch.setattr(f"{m}._strategy_context", lambda *a, **k: "dummy context")
    monkeypatch.setattr(f"{m}._account_cv_language", lambda *a, **k: "en")
    monkeypatch.setattr(f"{m}.call", _fake_call(captured, stop_reason))
    db = MagicMock()
    db.execute.return_value.scalar_one_or_none.return_value = SimpleNamespace(
        content_md="# Master CV\n\nRoles."
    )
    return write_cover_letter(db, uuid4(), "Job ad text", "default")


def _invoke_career_brief(monkeypatch, captured, stop_reason):
    m = "app.agents.career_brief"
    monkeypatch.setattr(f"{m}.get_prompt", lambda *a, **k: "dummy prompt")
    monkeypatch.setattr(f"{m}._strategy_context", lambda *a, **k: "dummy context")
    monkeypatch.setattr(f"{m}._account_cv_language", lambda *a, **k: "en")
    monkeypatch.setattr(f"{m}.call", _fake_call(captured, stop_reason))
    return compose_career_brief(MagicMock(), uuid4())


def _invoke_enrich_clean(monkeypatch, captured, stop_reason):
    m = "app.agents.enrich"
    monkeypatch.setattr(f"{m}.get_prompt", lambda *a, **k: "dummy prompt")
    monkeypatch.setattr(f"{m}._account_interface_language", lambda *a, **k: "en")
    monkeypatch.setattr(f"{m}.call", _fake_call(captured, stop_reason))
    return clean_career_base(MagicMock(), uuid4(), "raw career base text")


_AGENTS = [
    pytest.param(_invoke_cover_letter, 8000, id="cover_letter"),
    pytest.param(_invoke_career_brief, 4000, id="career_brief"),
    pytest.param(_invoke_enrich_clean, 6000, id="enrich_clean"),
]


@pytest.mark.parametrize("invoke,expected_max_tokens", _AGENTS)
class TestProseTruncationGuard:
    def test_max_tokens_stop_reason_raises(self, monkeypatch, invoke, expected_max_tokens) -> None:
        with pytest.raises(LLMError, match="truncated"):
            invoke(monkeypatch, {}, "max_tokens")

    def test_end_turn_returns_output(self, monkeypatch, invoke, expected_max_tokens) -> None:
        assert invoke(monkeypatch, {}, "end_turn") == _OUTPUT

    def test_passes_meta_dict_and_expected_ceiling(
        self, monkeypatch, invoke, expected_max_tokens
    ) -> None:
        captured: dict = {}
        invoke(monkeypatch, captured, "end_turn")
        assert captured["kwargs"]["max_tokens"] == expected_max_tokens
        # Without a meta dict the guard above can never fire, and the test
        # would pass for the wrong reason.
        assert isinstance(captured["kwargs"].get("meta"), dict)


class TestJsonAgentsNeedNoGuard:
    """Why linkedin / normalizer / cv_splitter / the enrich extractors were
    left alone: `_extract_json` takes `t[t.find("{") : t.rfind("}") + 1]`, and
    every way a response can be cut off leaves that substring unparseable."""

    @pytest.mark.parametrize(
        "truncated",
        [
            pytest.param('{"headline": "Senior Engineer", "summary": "I spent', id="no-close"),
            pytest.param('{"roles": [{"title": "Engineer"}, {"title": "Mana', id="mid-array"),
            pytest.param('{"a": {"b": 1}, "c": "unterminated', id="nested-brace-decoy"),
        ],
    )
    def test_truncated_json_raises(self, truncated: str) -> None:
        with pytest.raises(LLMError):
            _extract_json(truncated)
