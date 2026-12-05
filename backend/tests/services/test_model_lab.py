"""Model lab service: OpenRouter response parsing, failure isolation, and which
models can be applied to a prompt."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from app.config import settings
from app.services import model_lab


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setattr(settings, "openrouter_api_key", "sk-or-test")


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_parses_output_usage_and_cost() -> None:
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["auth"] = req.headers["authorization"]
        seen["body"] = req.read()
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "hello"}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 8, "cost": 0.0012,
                      "prompt_tokens_details": {"cached_tokens": 100}},
        })

    async def go():
        async with _client(handler) as c:
            return await model_lab._run_one(c, "openai/gpt-5", "sys", "hi", 100, 0.2)

    r = asyncio.run(go())
    assert r["output"] == "hello" and r["error"] is None
    assert (r["prompt_tokens"], r["completion_tokens"], r["cached_tokens"]) == (120, 8, 100)
    assert r["cost_usd"] == 0.0012
    assert r["latency_ms"] is not None
    assert seen["auth"] == "Bearer sk-or-test"
    assert b'"temperature":0.2' in seen["body"].replace(b" ", b"")


def test_upstream_error_is_reported_not_raised() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "model not found"}})

    async def go():
        async with _client(handler) as c:
            return await model_lab._run_one(c, "nope/model", "sys", "hi", 100, None)

    r = asyncio.run(go())
    assert r["output"] is None and r["error"] == "model not found"


def test_unconfigured_refuses(monkeypatch) -> None:
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    with pytest.raises(model_lab.LabNotConfigured):
        asyncio.run(model_lab.run(["a/b"], "s", "u"))


@pytest.mark.parametrize(
    ("openrouter_id", "expected"),
    [
        ("anthropic/claude-opus-4.8", "claude-opus-4-8"),
        ("anthropic/claude-haiku-4.5", "claude-haiku-4-5-20251001"),
        ("anthropic/claude-sonnet-5:beta", "claude-sonnet-5"),
        ("anthropic/claude-sonnet-4.6", "claude-sonnet-4-6"),
        ("anthropic/claude-sonnet-4", None),
        ("openai/gpt-5", None),
        ("anthropic/claude-2", None),
        (None, None),
    ],
)
def test_applies_as(openrouter_id, expected) -> None:
    assert model_lab.applies_as(openrouter_id) == expected
