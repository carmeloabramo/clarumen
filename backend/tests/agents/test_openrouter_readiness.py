"""PR 8 of the Dec 2026 prompt fix plan: provider readiness.

- The four call()-bypass agents respect the model set in Admin -> Prompts.
- `cache_control` is only sent to providers that honour it.
- `call_json` parses once and retries once, except after a max_tokens cutoff.
- achievements_extract accepts the v3 object shape and the old bare array.
"""
from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

import app.agents as agents
from app.agents import LLMError, bypass_model, call_json
from app.config import settings

# ── bypass_model ─────────────────────────────────────────────────────────────


def test_bypass_model_without_db_uses_pinned() -> None:
    assert bypass_model(None, "safety_distress", "pinned") == "pinned"


def test_bypass_model_prefers_the_admin_row(monkeypatch) -> None:
    monkeypatch.setattr(agents, "_load_prompt_row", lambda db, kind: ("body", "row-model", None))
    assert bypass_model(object(), "safety_distress", "pinned") == "row-model"


def test_bypass_model_null_row_model_uses_pinned(monkeypatch) -> None:
    monkeypatch.setattr(agents, "_load_prompt_row", lambda db, kind: ("body", None, None))
    assert bypass_model(object(), "safety_distress", "pinned") == "pinned"


def test_bypass_model_never_raises(monkeypatch) -> None:
    def boom(db, kind):
        raise RuntimeError("db down")

    monkeypatch.setattr(agents, "_load_prompt_row", boom)
    assert bypass_model(object(), "safety_distress", "pinned") == "pinned"


# ── cache_control gating ─────────────────────────────────────────────────────

_BLOCKS = [
    {"type": "text", "text": "prompt"},
    {"type": "text", "text": "ctx", "cache_control": {"type": "ephemeral"}},
]


@pytest.mark.parametrize("provider", ["anthropic", "bedrock", "openrouter"])
def test_cache_control_kept_where_honoured(monkeypatch, provider) -> None:
    # OpenRouter's Messages endpoint honours it for Claude (verified 2026-12-06).
    monkeypatch.setattr(settings, "llm_provider", provider)
    assert agents._system_for_provider(_BLOCKS) is _BLOCKS


def test_cache_control_stripped_elsewhere(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "some-future-provider")
    out = agents._system_for_provider(_BLOCKS)
    assert out == [{"type": "text", "text": "prompt"}, {"type": "text", "text": "ctx"}]
    assert "cache_control" in _BLOCKS[1], "input must not be mutated"


# ── call_json ────────────────────────────────────────────────────────────────


def _fake_call(replies: list[str], seen: list[dict], *, truncated: bool = False):
    def fake(agent_name, db, account_id, **kw):
        seen.append(kw)
        if kw.get("meta") is not None:
            kw["meta"]["truncated"] = truncated
        return replies[len(seen) - 1]

    return fake


def test_call_json_parses_first_reply(monkeypatch) -> None:
    seen: list[dict] = []
    monkeypatch.setattr(agents, "call", _fake_call(['```json\n{"a": 1}\n```'], seen))
    assert call_json("x", None, uuid4(), system_blocks=[], user_text="u") == {"a": 1}
    assert len(seen) == 1


def test_call_json_retries_once_with_reminder(monkeypatch) -> None:
    seen: list[dict] = []
    monkeypatch.setattr(agents, "call", _fake_call(["not json", '{"a": 2}'], seen))
    assert call_json("x", None, uuid4(), system_blocks=[], user_text="u") == {"a": 2}
    assert len(seen) == 2
    assert seen[1]["user_text"].startswith("u")
    assert agents.JSON_RETRY_REMINDER in seen[1]["user_text"]


def test_call_json_raises_after_second_failure(monkeypatch) -> None:
    seen: list[dict] = []
    monkeypatch.setattr(agents, "call", _fake_call(["nope", "still nope"], seen))
    with pytest.raises(LLMError):
        call_json("x", None, uuid4(), system_blocks=[], user_text="u")
    assert len(seen) == 2


def test_call_json_does_not_retry_a_truncated_reply(monkeypatch) -> None:
    seen: list[dict] = []
    fake = _fake_call(['{"a": "cut', '{"a": 3}'], seen, truncated=True)
    monkeypatch.setattr(agents, "call", fake)
    with pytest.raises(LLMError):
        call_json("x", None, uuid4(), system_blocks=[], user_text="u")
    assert len(seen) == 1


# ── bypass agents use the resolved model ─────────────────────────────────────


class _FakeClient:
    def __init__(self, reply: str, seen: list[dict]):
        self._reply = reply
        self._seen = seen
        self.messages = self

    def create(self, **kw):
        self._seen.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(text=self._reply)])


def test_check_distress_with_prompt_uses_its_model_and_skips_db(monkeypatch) -> None:
    from app.agents import safety

    seen: list[dict] = []
    monkeypatch.setattr(safety, "llm_configured", lambda: True)
    monkeypatch.setattr(
        safety, "make_sync_client", lambda **k: _FakeClient('{"distress": false}', seen)
    )
    monkeypatch.setattr(safety, "_resolve_system", lambda db: pytest.fail("db was read"))
    assert safety.check_distress("rough week", prompt=("sys", "admin-model")) is False
    assert seen[0]["model"] == "admin-model"
    assert seen[0]["system"] == "sys"


def test_topic_classify_with_prompt_uses_its_model(monkeypatch) -> None:
    from app.agents import topic_classifier

    seen: list[dict] = []
    monkeypatch.setattr(topic_classifier, "llm_configured", lambda: True)
    monkeypatch.setattr(
        topic_classifier, "make_sync_client", lambda **k: _FakeClient('{"on_topic": true}', seen)
    )
    out = topic_classifier.classify("my CV", prompt=("sys", "admin-model"))
    assert out == {"on_topic": True}
    assert seen[0]["model"] == "admin-model"


def test_restructurer_reads_the_admin_model(monkeypatch) -> None:
    from app.agents import role_summary_restructurer as rsr

    seen: list[dict] = []
    monkeypatch.setattr(rsr, "llm_configured", lambda: True)
    monkeypatch.setattr(rsr, "_resolve_system", lambda db: "sys")
    monkeypatch.setattr(rsr, "bypass_model", lambda db, kind, pinned: "admin-model")
    monkeypatch.setattr(
        rsr, "make_sync_client",
        lambda **k: _FakeClient('```json\n{"bullets": ["Led a team"]}\n```', seen),
    )
    assert rsr.restructure_role_summary("I led a team.", db=object()) == ["Led a team"]
    assert seen[0]["model"] == "admin-model"


# ── achievements_extract shape ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "reply",
    ['{"achievements": [{"title": "Shipped X"}]}', '[{"title": "Shipped X"}]'],
)
def test_achievements_accepts_object_and_legacy_array(monkeypatch, reply) -> None:
    from app.agents import enrich

    monkeypatch.setattr(enrich, "get_prompt", lambda db, kind: "sys")
    monkeypatch.setattr(agents, "call", lambda *a, **k: reply)
    assert enrich.extract_achievements_from_md(None, uuid4(), "md") == [{"title": "Shipped X"}]


def test_achievements_rejects_object_without_list(monkeypatch) -> None:
    from app.agents import enrich

    monkeypatch.setattr(enrich, "get_prompt", lambda db, kind: "sys")
    monkeypatch.setattr(agents, "call", lambda *a, **k: '{"items": []}')
    with pytest.raises(LLMError):
        enrich.extract_achievements_from_md(None, uuid4(), "md")
