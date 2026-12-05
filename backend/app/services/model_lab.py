"""Model lab: run one prompt + test input through up to 3 models via OpenRouter.

Admin-only comparison tool (Admin -> Model lab). It deliberately does NOT go
through `agents.call()`: it is not product traffic, touches no account's budget
and must never carry user data — OpenRouter routes to providers outside the EU,
while every production call stays on Bedrock `eu-central-1`.

OpenRouter returns the charge for each call in `usage.cost` (credits, 1 credit =
1 USD), so the cost shown is what was actually billed rather than an estimate
from `agents/pricing.py`.
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Any

import httpx

from app.config import settings

MAX_MODELS = 3
_TIMEOUT = httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0)
_MODELS_TTL = 3600.0
_models_cache: tuple[float, list[dict[str, Any]]] | None = None

def applies_as(openrouter_id: str | None) -> str | None:
    """The Admin -> Prompts model name an OpenRouter id maps to, or None.

    Only Claude models can be applied: production routes Claude through
    Bedrock EU and has no path for other vendors yet. `anthropic/claude-opus-4.8`
    -> `claude-opus-4-8`; the result must be one Admin -> Prompts accepts.
    """
    from app.api.admin import ALLOWED_PROMPT_MODELS

    if not openrouter_id or not openrouter_id.startswith("anthropic/claude-"):
        return None
    name = openrouter_id.removeprefix("anthropic/").split(":")[0].replace(".", "-")
    if name in ALLOWED_PROMPT_MODELS:
        return name
    # Only a date suffix counts (haiku-4-5 -> haiku-4-5-20251001), so that
    # `claude-sonnet-4` does not match `claude-sonnet-4-6`.
    dated = [m for m in ALLOWED_PROMPT_MODELS if re.fullmatch(re.escape(name) + r"-\d{8}", m)]
    return dated[0] if len(dated) == 1 else None


class LabNotConfigured(Exception):
    pass


def configured() -> bool:
    return bool(settings.openrouter_api_key)


def _headers() -> dict[str, str]:
    if not configured():
        raise LabNotConfigured
    return {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        # Optional attribution headers OpenRouter uses for its dashboard.
        "HTTP-Referer": settings.base_url,
        "X-Title": "Clarumen model lab",
    }


async def list_models() -> list[dict[str, Any]]:
    """Text models OpenRouter offers, with USD per 1M token prices. Cached 1h."""
    global _models_cache
    now = time.monotonic()
    if _models_cache and now - _models_cache[0] < _MODELS_TTL:
        return _models_cache[1]
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        r = await client.get(f"{settings.openrouter_base_url}/models", headers=_headers())
        r.raise_for_status()
    out: list[dict[str, Any]] = []
    for m in r.json().get("data", []):
        pricing = m.get("pricing") or {}
        try:
            prompt = float(pricing.get("prompt") or 0) * 1_000_000
            completion = float(pricing.get("completion") or 0) * 1_000_000
        except (TypeError, ValueError):
            continue
        out.append(
            {
                "id": m.get("id"),
                "name": m.get("name") or m.get("id"),
                "context_length": m.get("context_length"),
                "input_usd_per_mtok": round(prompt, 4),
                "output_usd_per_mtok": round(completion, 4),
                "applies_as": applies_as(m.get("id")),
            }
        )
    out.sort(key=lambda m: m["id"] or "")
    _models_cache = (now, out)
    return out


async def _run_one(
    client: httpx.AsyncClient,
    model: str,
    system_prompt: str,
    user_input: str,
    max_tokens: int,
    temperature: float | None,
) -> dict[str, Any]:
    return await _run_messages(
        client,
        model,
        [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_input},
        ],
        max_tokens,
        temperature,
    )


async def _run_messages(
    client: httpx.AsyncClient,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int,
    temperature: float | None,
) -> dict[str, Any]:
    """One OpenAI-style chat call (system first, then the conversation)."""
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
    }
    if temperature is not None:
        body["temperature"] = temperature
    started = time.perf_counter()
    result: dict[str, Any] = {
        "model": model,
        "output": None,
        "error": None,
        "latency_ms": None,
        "prompt_tokens": None,
        "completion_tokens": None,
        "cached_tokens": None,
        "cost_usd": None,
        "applies_as": applies_as(model),
    }
    try:
        r = await client.post(
            f"{settings.openrouter_base_url}/chat/completions", headers=_headers(), json=body
        )
        result["latency_ms"] = int((time.perf_counter() - started) * 1000)
        data = r.json() if r.content else {}
        if r.status_code >= 400 or "error" in data:
            err = data.get("error") if isinstance(data, dict) else None
            msg = err.get("message") if isinstance(err, dict) else None
            result["error"] = (msg or f"HTTP {r.status_code}")[:500]
            return result
        choice = (data.get("choices") or [{}])[0]
        result["output"] = (choice.get("message") or {}).get("content") or ""
        usage = data.get("usage") or {}
        result["prompt_tokens"] = usage.get("prompt_tokens")
        result["completion_tokens"] = usage.get("completion_tokens")
        result["cached_tokens"] = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        result["cost_usd"] = usage.get("cost")
    except httpx.HTTPError as e:
        result["latency_ms"] = int((time.perf_counter() - started) * 1000)
        result["error"] = f"{type(e).__name__}: {e}"[:500]
    return result


async def run(
    models: list[str],
    system_prompt: str,
    user_input: str,
    *,
    max_tokens: int = 2000,
    temperature: float | None = None,
) -> list[dict[str, Any]]:
    """Run the same prompt through each model in parallel. One failure doesn't
    sink the others: its row carries `error` instead of `output`."""
    _headers()  # fail fast when unconfigured
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        return list(
            await asyncio.gather(
                *[
                    _run_one(client, m, system_prompt, user_input, max_tokens, temperature)
                    for m in models
                ]
            )
        )


async def run_messages(
    client: httpx.AsyncClient,
    models: list[str],
    messages: list[dict[str, str]],
    *,
    max_tokens: int,
    temperature: float | None = None,
) -> list[dict[str, Any]]:
    """Same as `run` for a whole conversation, on a caller-owned client (the
    test-suite runner shares one client across every case of a batch)."""
    _headers()
    return list(
        await asyncio.gather(
            *[_run_messages(client, m, messages, max_tokens, temperature) for m in models]
        )
    )


def new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=_TIMEOUT)
