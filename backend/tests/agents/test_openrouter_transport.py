"""OpenRouter as LLM_PROVIDER (Ship 1, dormant until the cutover commit).

No network. Covers what the 2026-12-06 spikes against eu.openrouter.ai showed
the transport must get right:

- EU residency: only https://eu.openrouter.ai is accepted, for production and
  the Model lab alike.
- The OpenRouter key never travels as, or alongside, a real Anthropic key.
- Same models as Bedrock on cutover; any vendor via a slug; rollback-safe.
- Model-aware "thinking off" (`disabled` 400s on non-Claude and Claude 5.5).
- Reply text skips thinking blocks; billed `usage.cost` is recorded, also
  when streaming and when the reply came back empty.
- No user / session / metadata fields (OpenRouter forwards them to Broadcast).
"""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app import agents
from app.agents import LLMError

KEY = "sk-or-v1-test-key"


@pytest.fixture
def openrouter_mode(monkeypatch):
    monkeypatch.setattr(agents.settings, "llm_provider", "openrouter")
    monkeypatch.setattr(agents.settings, "openrouter_llm_api_key", KEY)
    monkeypatch.setattr(agents.settings, "openrouter_llm_base_url", "https://eu.openrouter.ai/api")
    monkeypatch.delenv("LLM_OPENROUTER_MODEL_MAP", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)


# ── EU residency guard ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "url", ["https://eu.openrouter.ai/api", "https://eu.openrouter.ai/api/v1/"]
)
def test_eu_host_accepted(url) -> None:
    assert agents.openrouter_eu_base_url(url, "X") == url.rstrip("/")


@pytest.mark.parametrize(
    "url",
    [
        "https://openrouter.ai/api",  # global routing: any region
        "https://us.openrouter.ai/api",
        "http://eu.openrouter.ai/api",  # not TLS
        "https://eu.openrouter.ai.evil.example/api",
        "",
    ],
)
def test_non_eu_host_refused_and_logged(url, caplog) -> None:
    with caplog.at_level(logging.ERROR), pytest.raises(LLMError):
        agents.openrouter_eu_base_url(url, "OPENROUTER_LLM_BASE_URL")
    assert "REFUSED" in caplog.text


def test_client_refuses_a_global_base_url(openrouter_mode, monkeypatch) -> None:
    monkeypatch.setattr(agents.settings, "openrouter_llm_base_url", "https://openrouter.ai/api")
    with pytest.raises(LLMError):
        agents.make_sync_client()


def test_model_lab_refuses_a_global_base_url(monkeypatch) -> None:
    from app.services import model_lab

    monkeypatch.setattr(model_lab.settings, "openrouter_base_url", "https://openrouter.ai/api/v1")
    with pytest.raises(model_lab.LabNotConfigured):
        model_lab._base_url()


# ── client construction ──────────────────────────────────────────────────────


def test_sync_client_uses_eu_url_and_only_the_openrouter_key(openrouter_mode, monkeypatch) -> None:
    # A real Anthropic key in the environment must not ride along to OpenRouter.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-REAL")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "sk-ant-REAL-TOKEN")
    client = agents.make_sync_client()
    assert str(client.base_url).startswith("https://eu.openrouter.ai/api")
    # Bearer only: an extra X-Api-Key made OpenRouter answer 401 "User not found".
    assert client.auth_headers == {"Authorization": f"Bearer {KEY}"}
    assert client.api_key is None


def test_async_client_uses_eu_url_and_only_the_openrouter_key(
    openrouter_mode, monkeypatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-REAL")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "sk-ant-REAL-TOKEN")
    client = agents.make_async_client()
    assert str(client.base_url).startswith("https://eu.openrouter.ai/api")
    assert client.auth_headers == {"Authorization": f"Bearer {KEY}"}
    assert client.api_key is None


def test_missing_key_raises(openrouter_mode, monkeypatch) -> None:
    monkeypatch.setattr(agents.settings, "openrouter_llm_api_key", "")
    assert agents.llm_configured() is False
    with pytest.raises(LLMError):
        agents.make_sync_client()


def test_llm_configured_with_key(openrouter_mode) -> None:
    assert agents.llm_configured() is True


# ── model names ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "logical, slug",
    [
        ("claude-opus-4-8", "anthropic/claude-opus-4.6"),
        ("claude-sonnet-5", "anthropic/claude-sonnet-4.6"),
        ("claude-sonnet-4-6", "anthropic/claude-sonnet-4.6"),
        ("claude-haiku-4-5-20251001", "anthropic/claude-haiku-4.5"),
    ],
)
def test_cutover_keeps_the_bedrock_models(openrouter_mode, logical, slug) -> None:
    assert agents.resolve_model(logical) == slug


@pytest.mark.parametrize(
    "slug", ["mistralai/mistral-large-4-0", "openai/gpt-5-mini", "anthropic/claude-sonnet-5.5"]
)
def test_any_vendor_slug_passes_through(openrouter_mode, slug) -> None:
    assert agents.resolve_model(slug) == slug


def test_unknown_logical_name_falls_back(openrouter_mode) -> None:
    assert agents.resolve_model("claude-unknown-9") == "anthropic/claude-sonnet-5.5"


def test_env_override_and_bad_entries(openrouter_mode, monkeypatch, caplog) -> None:
    monkeypatch.setenv(
        "LLM_OPENROUTER_MODEL_MAP",
        '{"claude-opus-4-8": "anthropic/claude-opus-4.8", "claude-sonnet-5": "not-a-slug"}',
    )
    with caplog.at_level(logging.ERROR):
        assert agents.resolve_model("claude-opus-4-8") == "anthropic/claude-opus-4.8"
        assert agents.resolve_model("claude-sonnet-5") == "anthropic/claude-sonnet-4.6"
    assert "IGNORED" in caplog.text


def test_slug_on_bedrock_falls_back_to_default(monkeypatch, caplog) -> None:
    """Rollback safety: a prompt row left on a slug still runs on Bedrock."""
    monkeypatch.setattr(agents.settings, "llm_provider", "bedrock")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BEDROCK_MODEL_MAP", raising=False)
    with caplog.at_level(logging.ERROR):
        assert agents.resolve_model("mistralai/mistral-large-4-0") == (
            "eu.anthropic.claude-sonnet-4-6"
        )
    assert "OpenRouter slug" in caplog.text


def test_slug_default_model_on_bedrock_does_not_recurse(monkeypatch) -> None:
    monkeypatch.setattr(agents.settings, "llm_provider", "bedrock")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-5-mini")
    monkeypatch.delenv("LLM_BEDROCK_MODEL_MAP", raising=False)
    assert agents.resolve_model("openai/gpt-5-mini").startswith("eu.anthropic.")


@pytest.mark.parametrize(
    "name, ok",
    [
        ("mistralai/mistral-large-4-0", True),
        ("claude-opus-4-8", False),
        ("eu.anthropic.claude-opus-4-6-v1", False),
        ("a/b/c", False),
        ("/x", False),
        ("x/", False),
    ],
)
def test_is_openrouter_slug(name, ok) -> None:
    assert agents.is_openrouter_slug(name) is ok


# ── request options ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "model, explicit_off, thinking",
    [
        ("eu.anthropic.claude-opus-4-6-v1", True, {"type": "disabled"}),
        ("anthropic/claude-haiku-4.5", True, {"type": "disabled"}),
        ("claude-haiku-4-5-20251001", False, None),  # bypass agents: unchanged on Bedrock
        ("eu.anthropic.claude-haiku-4-5-20251001-v1:0", False, None),
        ("claude-sonnet-5", False, {"type": "disabled"}),  # thinks by default if omitted
        ("anthropic/claude-sonnet-5.5", True, {"type": "between_tools"}),
        ("anthropic/claude-sonnet-5.5", False, {"type": "between_tools"}),
        ("anthropic/claude-fable-5", True, {"type": "between_tools"}),
        # Haiku 5.5 400s on between_tools and takes disabled (probe 2026-12-06).
        ("anthropic/claude-haiku-5.5", True, {"type": "disabled"}),
        ("anthropic/claude-haiku-5.5", False, {"type": "disabled"}),
    ],
)
def test_thinking_off_is_model_aware(model, explicit_off, thinking) -> None:
    opts = agents.request_options(model, None, 100, explicit_off=explicit_off)
    assert opts.get("thinking") == thinking
    assert "output_config" not in opts
    assert opts["max_tokens"] == 100


@pytest.mark.parametrize("model", ["mistralai/mistral-large-4-0", "openai/gpt-5-mini"])
def test_non_claude_off_is_effort_low_with_no_thinking_key(model) -> None:
    opts = agents.request_options(model, None, 60, explicit_off=False)
    assert "thinking" not in opts  # `disabled` 400s on every non-Claude model tried
    assert opts["output_config"] == {"effort": "low"}
    assert opts["max_tokens"] == agents.NON_CLAUDE_MIN_MAX_TOKENS


def test_non_claude_keeps_a_larger_budget() -> None:
    assert agents.request_options("openai/gpt-5-mini", None, 16000)["max_tokens"] == 16000


@pytest.mark.parametrize("model", ["anthropic/claude-opus-4.6", "mistralai/mistral-large-4-0"])
def test_effort_set_is_adaptive_on_any_model(model) -> None:
    opts = agents.request_options(model, "medium", 8000)
    assert opts["thinking"] == {"type": "adaptive"}
    assert opts["output_config"] == {"effort": "medium"}


# ── response parsing ─────────────────────────────────────────────────────────


def test_response_text_skips_thinking_blocks() -> None:
    msg = SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking="hmm"),
            SimpleNamespace(type="redacted_thinking", data="..."),
            SimpleNamespace(type="text", text='{"a": '),
            SimpleNamespace(type="text", text="1}"),
        ]
    )
    assert agents.response_text(msg) == '{"a": 1}'


def test_response_text_empty_when_only_thinking() -> None:
    assert agents.response_text(SimpleNamespace(content=[SimpleNamespace(type="thinking")])) == ""


@pytest.mark.parametrize(
    "usage, expected",
    [
        (SimpleNamespace(cost=0.00017), 0.00017),
        (SimpleNamespace(model_extra={"cost": 2.5e-05}), 2.5e-05),
        (SimpleNamespace(cost=float("nan")), None),
        (SimpleNamespace(cost=float("inf")), None),
        (SimpleNamespace(cost=-0.01), None),
        (SimpleNamespace(cost=True), None),
        (SimpleNamespace(), None),
        (None, None),
        (MagicMock(), None),  # Bedrock / direct API usage objects carry no cost
    ],
)
def test_usage_cost_usd(usage, expected) -> None:
    assert agents.usage_cost_usd(usage) == expected


# ── call() / call_stream() on OpenRouter ─────────────────────────────────────

_FORBIDDEN = {"user", "metadata", "session_id", "trace", "extra_body", "extra_headers"}


def _msg(content, *, cost=0.0004, stop="end_turn", out=40):
    usage = SimpleNamespace(
        input_tokens=30, output_tokens=out, cache_creation_input_tokens=0,
        cache_read_input_tokens=0, cost=cost,
    )
    return SimpleNamespace(content=content, usage=usage, stop_reason=stop)


@pytest.fixture
def call_patches(openrouter_mode):
    with (
        patch("app.services.budget.check"),
        patch("app.agents.Anthropic") as anthropic_cls,
        patch("app.agents._record_usage") as record_usage,
        patch("app.services.output_filter.scan", return_value=None),
    ):
        client = MagicMock()
        anthropic_cls.return_value = client
        yield client, record_usage


def test_call_sends_no_identifiers_and_records_real_cost(call_patches) -> None:
    client, record_usage = call_patches
    client.messages.create.return_value = _msg(
        [SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text="hi")]
    )
    out = agents.call(
        "coach", MagicMock(), uuid4(), system_blocks=[{"type": "text", "text": "s"}],
        user_text="u",
    )
    assert out == "hi"
    kw = client.messages.create.call_args.kwargs
    assert not (_FORBIDDEN & kw.keys())
    assert kw["model"] == "anthropic/claude-sonnet-5.5"
    # Sonnet 5.5 (the default since 0272) 400s on `disabled`.
    assert kw["thinking"] == {"type": "between_tools"}
    assert record_usage.call_args.kwargs["cost_usd"] == 0.0004
    # usage keeps the logical name
    assert record_usage.call_args.args[2] == "claude-sonnet-5-5"


def test_call_records_usage_for_an_empty_reasoning_only_reply(call_patches) -> None:
    client, record_usage = call_patches
    client.messages.create.return_value = _msg(
        [SimpleNamespace(type="thinking")], stop="max_tokens", out=2048
    )
    with pytest.raises(LLMError, match="max_tokens"):
        agents.call("x", MagicMock(), uuid4(), system_blocks=[], user_text="u")
    args, kwargs = record_usage.call_args
    assert args[4] == 2048 and args[6] is False
    assert kwargs["cost_usd"] == 0.0004


class _FakeStream:
    def __init__(self, events, final):
        self._events = events
        self._final = final

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __aiter__(self):
        async def gen():
            for e in self._events:
                yield e

        return gen()

    async def get_final_message(self):
        return self._final


def test_call_stream_takes_cost_from_message_delta(openrouter_mode, monkeypatch) -> None:
    events = [
        SimpleNamespace(type="thinking", thinking="..."),
        SimpleNamespace(type="text", text="Hel"),
        SimpleNamespace(type="text", text="lo"),
        SimpleNamespace(type="message_delta", usage=SimpleNamespace(cost=0.00031)),
    ]
    final = _msg([SimpleNamespace(type="text", text="Hello")], cost=None)
    client = MagicMock()
    client.messages.stream = lambda **kw: (seen.append(kw), _FakeStream(events, final))[1]
    seen: list[dict] = []
    recorded: list[tuple] = []
    monkeypatch.setattr(agents, "_get_async_client", lambda: client)
    monkeypatch.setattr("app.services.budget.check", lambda db, aid: None)
    monkeypatch.setattr(agents, "_record_usage", lambda *a, **k: recorded.append((a, k)))
    monkeypatch.setattr("app.services.output_filter.scan", lambda t: None)

    async def consume() -> list[str]:
        return [d async for d in agents.call_stream(
            "coach", MagicMock(), uuid4(), system_blocks=[],
            messages=[{"role": "user", "content": "u"}],
        )]

    out = asyncio.run(consume())
    assert "".join(out) == "Hello"
    assert recorded[0][1]["cost_usd"] == 0.00031
    assert not (_FORBIDDEN & seen[0].keys())


def _stream_harness(monkeypatch, events, final):
    seen: list[dict] = []
    recorded: list[tuple] = []
    client = MagicMock()
    client.messages.stream = lambda **kw: (seen.append(kw), _FakeStream(events, final))[1]
    monkeypatch.setattr(agents, "_get_async_client", lambda: client)
    monkeypatch.setattr("app.services.budget.check", lambda db, aid: None)
    monkeypatch.setattr(agents, "_record_usage", lambda *a, **k: recorded.append((a, k)))
    monkeypatch.setattr("app.services.output_filter.scan", lambda t: None)

    async def consume() -> list[str]:
        return [d async for d in agents.call_stream(
            "coach", MagicMock(), uuid4(), system_blocks=[],
            messages=[{"role": "user", "content": "u"}],
        )]

    return asyncio.run(consume()), seen, recorded


def test_call_stream_keeps_a_reported_zero_cost(openrouter_mode, monkeypatch) -> None:
    # A free model reports cost 0.0: that is a real charge, not "missing", and
    # must not fall back to the Claude price table.
    events = [
        SimpleNamespace(type="text", text="ok"),
        SimpleNamespace(type="message_delta", usage=SimpleNamespace(cost=0.0)),
    ]
    final = _msg([SimpleNamespace(type="text", text="ok")], cost=None)
    _, _, recorded = _stream_harness(monkeypatch, events, final)
    assert recorded[0][1]["cost_usd"] == 0.0


def test_call_stream_on_bedrock_is_unchanged(monkeypatch) -> None:
    # The ADR promises "dormant": Bedrock through the new event loop must send
    # the same request (Bedrock id, thinking disabled, no effort) and stream the
    # same text, with no provider cost (Bedrock reports tokens only).
    monkeypatch.setattr(agents.settings, "llm_provider", "bedrock")
    monkeypatch.delenv("LLM_BEDROCK_MODEL_MAP", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    events = [
        SimpleNamespace(type="text", text="Hel"),
        SimpleNamespace(type="content_block_stop"),
        SimpleNamespace(type="text", text="lo"),
        SimpleNamespace(type="message_delta", usage=SimpleNamespace(output_tokens=2)),
    ]
    final = _msg([SimpleNamespace(type="text", text="Hello")], cost=None)
    out, seen, recorded = _stream_harness(monkeypatch, events, final)
    assert "".join(out) == "Hello"
    assert seen[0]["model"] == "eu.anthropic.claude-sonnet-4-6"
    assert seen[0]["thinking"] == {"type": "disabled"}
    assert "output_config" not in seen[0]
    assert not (_FORBIDDEN & seen[0].keys())
    assert recorded[0][1]["cost_usd"] is None
    assert recorded[0][0][2] == "claude-sonnet-5-5"


# ── bypass agents record usage ───────────────────────────────────────────────


def _usage_msg(text: str, cost=0.00002):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(
            input_tokens=50, output_tokens=5, cache_creation_input_tokens=0,
            cache_read_input_tokens=0, cost=cost,
        ),
    )


def test_record_bypass_usage_needs_an_account(monkeypatch) -> None:
    recorded: list = []
    monkeypatch.setattr(agents, "_record_usage", lambda *a, **k: recorded.append((a, k)))
    agents.record_bypass_usage(None, "safety_distress", "m", _usage_msg("{}"), 0.0)
    agents.record_bypass_usage(uuid4(), "safety_distress", "m", SimpleNamespace(), 0.0)
    assert recorded == []


def test_record_bypass_usage_never_raises(monkeypatch, caplog) -> None:
    def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(agents, "_record_usage", boom)
    agents.record_bypass_usage(uuid4(), "safety_distress", "m", _usage_msg("{}"), 0.0)
    assert "record_bypass_usage failed" in caplog.text


@pytest.mark.parametrize("agent", ["safety", "topic", "restructurer"])
def test_classifiers_record_usage_with_the_logical_model(monkeypatch, agent) -> None:
    from app.agents import role_summary_restructurer as rsr
    from app.agents import safety, topic_classifier

    recorded: list = []
    monkeypatch.setattr(agents, "_record_usage", lambda *a, **k: recorded.append((a, k)))
    aid = uuid4()
    if agent == "safety":
        mod, reply = safety, '{"distress": false}'
    elif agent == "topic":
        mod, reply = topic_classifier, '{"on_topic": true}'
    else:
        mod, reply = rsr, '{"bullets": ["Led a team"]}'
        monkeypatch.setattr(rsr, "_resolve_system", lambda db: "sys")
        monkeypatch.setattr(rsr, "bypass_model", lambda db, kind, pinned: "claude-haiku-4-5")
    client = MagicMock()
    client.messages.create.return_value = _usage_msg(reply)
    monkeypatch.setattr(mod, "llm_configured", lambda: True)
    monkeypatch.setattr(mod, "make_sync_client", lambda **k: client)
    if agent == "safety":
        safety.check_distress("fine", prompt=("sys", "claude-haiku-4-5"), account_id=aid)
    elif agent == "topic":
        topic_classifier.classify("my CV", prompt=("sys", "claude-haiku-4-5"), account_id=aid)
    else:
        rsr.restructure_role_summary("I led a team.", db=object(), account_id=aid)
    (args, kwargs), = recorded
    assert args[0] == aid
    assert args[2] == "claude-haiku-4-5"
    assert args[6] is True
    assert kwargs["cost_usd"] == 0.00002


def test_admin_spend_sum_is_an_integer_of_exact_spend() -> None:
    from sqlalchemy.dialects import postgresql

    from app.models.usage import sum_spent_cents

    sql = str(sum_spent_cents().compile(dialect=postgresql.dialect()))
    assert "round(sum(coalesce(" in sql.lower()
    assert "cost_usd_micros" in sql and "AS INTEGER" in sql


# ── _record_usage cost derivation ────────────────────────────────────────────


class _Session:
    def __init__(self, sink):
        self.sink = sink

    def add(self, obj):
        self.sink.append(obj)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.mark.parametrize(
    "cost, micros, cents",
    [
        (0.0000627, 63, 0),  # sub-cent classifier call: exact in micros
        (0.0234, 23400, 2),
        (float("nan"), None, None),  # falls back to the price table
        (-1.0, None, None),
    ],
)
def test_record_usage_stores_reported_cost(monkeypatch, cost, micros, cents) -> None:
    rows: list = []
    monkeypatch.setattr("app.db.SessionLocal", lambda: _Session(rows))
    monkeypatch.setattr("app.services.spend_anomaly.check_and_flag", lambda *a, **k: None)
    agents._record_usage(
        uuid4(), "safety", "mistralai/mistral-small-2603", 26, 3, 400, True, cost_usd=cost,
    )
    row = rows[0]
    assert row.cost_usd_micros == micros
    if cents is not None:
        assert row.cost_cents == cents
    else:
        from app.agents.pricing import cost_cents

        assert row.cost_cents == cost_cents("mistralai/mistral-small-2603", 26, 3)


# ── Admin -> Prompts model validation, Model lab apply ───────────────────────


def test_admin_rejects_slug_while_on_bedrock(monkeypatch) -> None:
    from app.api import admin

    monkeypatch.setattr(admin.settings, "llm_provider", "bedrock")
    with pytest.raises(HTTPException) as e:
        admin._validate_prompt_model("mistralai/mistral-large-4-0")
    assert e.value.status_code == 422


def test_admin_accepts_catalogued_slug_on_openrouter(openrouter_mode, monkeypatch) -> None:
    from app.api import admin
    from app.services import model_lab

    monkeypatch.setattr(model_lab, "eu_catalogue_ids", lambda: frozenset({"openai/gpt-5-mini"}))
    admin._validate_prompt_model("openai/gpt-5-mini")
    admin._validate_prompt_model("claude-sonnet-4-6")
    with pytest.raises(HTTPException) as e:
        admin._validate_prompt_model("openai/gpt-typo")
    assert e.value.status_code == 422


def test_admin_503_when_catalogue_unreachable(openrouter_mode, monkeypatch) -> None:
    import httpx

    from app.api import admin
    from app.services import model_lab

    def down():
        raise httpx.ConnectError("down")

    monkeypatch.setattr(model_lab, "eu_catalogue_ids", down)
    with pytest.raises(HTTPException) as e:
        admin._validate_prompt_model("openai/gpt-5-mini")
    assert e.value.status_code == 503


def test_admin_rejects_garbage(openrouter_mode) -> None:
    from app.api import admin

    with pytest.raises(HTTPException) as e:
        admin._validate_prompt_model("gpt5")
    assert e.value.status_code == 422


def test_applies_as_any_vendor_on_openrouter(openrouter_mode) -> None:
    from app.services.model_lab import applies_as

    assert applies_as("mistralai/mistral-large-4-0") == "mistralai/mistral-large-4-0"
    assert applies_as("anthropic/claude-sonnet-4.6") == "claude-sonnet-4-6"
    # Listed in Admin -> Prompts since 0272: applies as the logical name.
    assert applies_as("anthropic/claude-sonnet-5.5") == "claude-sonnet-5-5"
    assert applies_as("anthropic/claude-opus-5.5") == "anthropic/claude-opus-5.5"


def test_applies_as_claude_only_on_bedrock(monkeypatch) -> None:
    from app.services.model_lab import applies_as

    monkeypatch.setattr(agents.settings, "llm_provider", "bedrock")
    assert applies_as("mistralai/mistral-large-4-0") is None
    assert applies_as("anthropic/claude-sonnet-4.6") == "claude-sonnet-4-6"
    assert applies_as("anthropic/claude-sonnet-5.5") == "claude-sonnet-5-5"
    assert applies_as("anthropic/claude-opus-5.5") is None


@pytest.mark.parametrize("explicit_off", [True, False])
def test_opus_55_off_is_adaptive_low(explicit_off) -> None:
    # between_tools and disabled both 400 on Opus 5.5 (probe 2026-12-06).
    opts = agents.request_options("anthropic/claude-opus-5.5", None, 2400,
                                  explicit_off=explicit_off)
    assert opts["thinking"] == {"type": "adaptive"}
    assert opts["output_config"] == {"effort": "low"}
    assert opts["max_tokens"] == 2400


def test_opus_55_keeps_a_set_effort() -> None:
    opts = agents.request_options("anthropic/claude-opus-5.5", "medium", 8000)
    assert opts["output_config"] == {"effort": "medium"}


# The two production models since 0272, through resolve_model + request_options
# exactly as call() does. Sonnet 5.5 400s on `disabled`; Haiku 5.5 400s on
# `between_tools`; after a Bedrock rollback both run as 4.x and take `disabled`.
@pytest.mark.parametrize(
    ("provider", "logical", "resolved", "thinking"),
    [
        ("openrouter", "claude-sonnet-5-5", "anthropic/claude-sonnet-5.5", "between_tools"),
        ("openrouter", "claude-haiku-5-5", "anthropic/claude-haiku-5.5", "disabled"),
        ("bedrock", "claude-sonnet-5-5", "eu.anthropic.claude-sonnet-4-6", "disabled"),
        ("bedrock", "claude-haiku-5-5", "eu.anthropic.claude-haiku-4-5-20251001-v1:0", "disabled"),
    ],
)
def test_production_models_get_the_thinking_off_they_accept(
    monkeypatch, provider, logical, resolved, thinking
) -> None:
    monkeypatch.setattr(agents.settings, "llm_provider", provider)
    monkeypatch.delenv("LLM_OPENROUTER_MODEL_MAP", raising=False)
    monkeypatch.delenv("LLM_BEDROCK_MODEL_MAP", raising=False)
    rid = agents.resolve_model(logical)
    assert rid == resolved
    opts = agents.request_options(rid, None, 1000)
    assert opts["thinking"] == {"type": thinking}
    assert "output_config" not in opts
