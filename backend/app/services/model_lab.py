"""Model lab: run one prompt + test input through up to 3 models via OpenRouter.

Admin-only comparison tool (Admin -> Model lab). It deliberately does NOT go
through `agents.call()`: it is not product traffic and touches no account's
budget. It runs on OpenRouter's EU endpoint (enforced), so it offers exactly
the models production could run, but with the `clarumen-lab` workspace key,
whose guardrail allows Safety Retention: some providers may keep prompts for
abuse monitoring. So it must only ever carry invented test data, never user
data.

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
# Lanes in a "compare makers" test-suite batch (each lane is one maker).
MAX_LANES = 5
_UA = {"X-Title": "Clarumen model lab"}
_TIMEOUT = httpx.Timeout(connect=10.0, read=180.0, write=30.0, pool=10.0)
_MODELS_TTL = 3600.0
_models_cache: tuple[float, list[dict[str, Any]]] | None = None

def applies_as(openrouter_id: str | None) -> str | None:
    """The Admin -> Prompts model name an OpenRouter id maps to, or None.

    On LLM_PROVIDER=openrouter any model can be applied: a Claude id that
    matches a logical name maps to it (`anthropic/claude-sonnet-4.6` ->
    `claude-sonnet-4-6`), anything else applies as the slug itself, which
    production sends through unchanged. On Bedrock / the direct API only the
    Claude logical names can be applied; the result must be one Admin ->
    Prompts accepts.
    """
    from app.agents import is_openrouter_slug
    from app.api.admin import ALLOWED_PROMPT_MODELS

    if not openrouter_id:
        return None
    on_openrouter = settings.llm_provider == "openrouter"
    if not openrouter_id.startswith("anthropic/claude-"):
        return openrouter_id if on_openrouter and is_openrouter_slug(openrouter_id) else None
    name = openrouter_id.removeprefix("anthropic/").split(":")[0].replace(".", "-")
    if name in ALLOWED_PROMPT_MODELS:
        return name
    # Only a date suffix counts (haiku-4-5 -> haiku-4-5-20251001), so that
    # `claude-sonnet-4` does not match `claude-sonnet-4-6`.
    dated = [m for m in ALLOWED_PROMPT_MODELS if re.fullmatch(re.escape(name) + r"-\d{8}", m)]
    if len(dated) == 1:
        return dated[0]
    return openrouter_id if on_openrouter else None


class LabNotConfigured(Exception):
    pass


def configured() -> bool:
    return bool(settings.openrouter_api_key)


def _base_url() -> str:
    """The EU base URL, or LabNotConfigured (logged at ERROR by the guard)."""
    from app.agents import LLMError, openrouter_eu_base_url

    try:
        return openrouter_eu_base_url(settings.openrouter_base_url, "OPENROUTER_BASE_URL")
    except LLMError as e:
        raise LabNotConfigured(str(e)) from e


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
    _headers()  # fail fast when unconfigured
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        # Deliberately WITHOUT the Authorization header: called with a key,
        # /models listed only the 20 Claude models (2026-12-06) while Mistral,
        # GPT and Gemini answered that same key. The public EU catalogue is the
        # accurate list; the workspace guardrail still decides at call time.
        r = await client.get(f"{_base_url()}/models", headers=_UA)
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
            f"{_base_url()}/chat/completions", headers=_headers(), json=body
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


_catalogue_cache: tuple[float, frozenset[str]] | None = None


def eu_catalogue_ids() -> frozenset[str]:
    """Model ids in OpenRouter's public EU catalogue, cached 1h. Sync, for the
    Admin -> Prompts whitelist (a slug that isn't listed would fail every call
    of that prompt). Needs no key: the catalogue is public, and the listing a
    key returns is incomplete (see `list_models`). Raises httpx.HTTPError when
    OpenRouter is unreachable; the caller decides how to fail.
    """
    global _catalogue_cache
    now = time.monotonic()
    if _catalogue_cache and now - _catalogue_cache[0] < _MODELS_TTL:
        return _catalogue_cache[1]
    from app.agents import openrouter_eu_base_url

    base = openrouter_eu_base_url(settings.openrouter_llm_base_url, "OPENROUTER_LLM_BASE_URL")
    r = httpx.get(f"{base}/v1/models", headers=_UA, timeout=_TIMEOUT)
    r.raise_for_status()
    ids = frozenset(m["id"] for m in r.json().get("data", []) if m.get("id"))
    _catalogue_cache = (now, ids)
    return ids


# --------------------------------------------------------------------------
# Production-shaped calls (test-suite batches, since 2026-12-06)
# --------------------------------------------------------------------------
#
# Test suites exist to choose production models on quality, cost and speed,
# so they send what production would send: the Anthropic Messages API through
# the same SDK, with `agents.request_options()` (model-aware thinking-off /
# effort and the token floor for reasoning models) and the prompt kind's
# `thinking_effort`. Chat Completions without those settings let reasoning
# models think freely, which misstates both cost and latency.
#
# Always the LAB key and the lab base URL (EU host enforced): never the
# production key, whose workspace carries real user data.


def new_prod_client() -> Any:
    """An AsyncAnthropic client on the lab workspace. Bearer only, no retries
    (a lab number should be one call, not three)."""
    from anthropic import AsyncAnthropic

    _headers()  # LabNotConfigured without a key
    base = _base_url().removesuffix("/v1")  # the SDK appends /v1/messages
    return AsyncAnthropic(
        base_url=base,
        auth_token=settings.openrouter_api_key,
        default_headers=_UA,
        max_retries=0,
        timeout=_TIMEOUT.read or 180.0,
    )


#: 429 handling for lab batches. OpenRouter limits new accounts to 20
#: requests a minute per model and a batch sends far more, so a rate-limited
#: call waits for the reset OpenRouter reports and tries again. Wait time is
#: never counted in `latency_ms`, so speed stays comparable across makers.
RATE_LIMIT_RETRIES = 3
RATE_LIMIT_MAX_WAIT_S = 65.0
_RATE_LIMIT_FALLBACK_S = 20.0
_sleep = asyncio.sleep  # patched in tests


def _find_header(obj: Any, name: str) -> str | None:
    """A header value from an OpenRouter error body, wherever it is nested
    (`metadata.headers` sits under `error` or at the top, depending on route)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and k.lower() == name.lower() and isinstance(v, str | int):
                return str(v)
            found = _find_header(v, name)
            if found is not None:
                return found
    return None


def rate_limit_wait_s(error: Exception, now_ms: float | None = None) -> float:
    """Seconds to wait before retrying a 429: `retry-after` if sent, else
    OpenRouter's `X-RateLimit-Reset` (epoch ms), else a fallback. Capped."""
    now_ms = time.time() * 1000 if now_ms is None else now_ms
    wait: float | None = None
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None) or {}
    retry_after = headers.get("retry-after") if hasattr(headers, "get") else None
    try:
        if retry_after is not None:
            wait = float(retry_after)
        else:
            reset = _find_header(getattr(error, "body", None), "X-RateLimit-Reset")
            if reset is not None:
                wait = (float(reset) - now_ms) / 1000 + 0.5
    except ValueError:
        wait = None
    if wait is None or wait <= 0:
        wait = _RATE_LIMIT_FALLBACK_S
    return min(wait, RATE_LIMIT_MAX_WAIT_S)


def _is_rate_limited(error: Exception) -> bool:
    return getattr(error, "status_code", None) == 429


async def run_like_prod(
    client: Any,
    model: str,
    system: list[str],
    messages: list[dict[str, str]],
    *,
    max_tokens: int,
    effort: str | None,
    temperature: float | None = None,
) -> dict[str, Any]:
    """One call shaped like production. Same result keys as `_run_messages`,
    plus `stop_reason`; never raises (a failure is the row's `error`)."""
    from app.agents import request_options, response_text, usage_cost_usd

    opts = request_options(model, effort, max_tokens)
    blocks: list[dict[str, Any]] = [{"type": "text", "text": t} for t in system if t]
    if len(blocks) > 1:
        # Production marks the per-profile context block for prompt caching.
        blocks[-1]["cache_control"] = {"type": "ephemeral"}
    kwargs: dict[str, Any] = {"model": model, "system": blocks, "messages": messages, **opts}
    # Adaptive thinking only accepts the default temperature.
    if temperature is not None and opts.get("thinking", {}).get("type") != "adaptive":
        kwargs["temperature"] = temperature
    result: dict[str, Any] = {
        "model": model,
        "output": None,
        "error": None,
        "latency_ms": None,
        "prompt_tokens": None,
        "completion_tokens": None,
        "cached_tokens": None,
        "cost_usd": None,
        "stop_reason": None,
        "applies_as": applies_as(model),
    }
    waits = 0
    started = time.perf_counter()
    try:
        while True:
            started = time.perf_counter()
            try:
                msg = await client.messages.create(**kwargs)
                break
            except Exception as e:
                if not _is_rate_limited(e) or waits >= RATE_LIMIT_RETRIES:
                    raise
                waits += 1
                await _sleep(rate_limit_wait_s(e))
        result["latency_ms"] = int((time.perf_counter() - started) * 1000)
        usage = getattr(msg, "usage", None)
        cache_read = getattr(usage, "cache_read_input_tokens", 0) or 0
        cache_write = getattr(usage, "cache_creation_input_tokens", 0) or 0
        result["output"] = response_text(msg)
        result["stop_reason"] = getattr(msg, "stop_reason", None)
        uncached = getattr(usage, "input_tokens", 0) or 0
        result["prompt_tokens"] = uncached + cache_read + cache_write
        result["completion_tokens"] = getattr(usage, "output_tokens", None)
        result["cached_tokens"] = cache_read
        result["cost_usd"] = usage_cost_usd(usage)
        if not result["output"]:
            result["error"] = f"Empty reply (stop_reason={result['stop_reason']})"
    except Exception as e:  # the SDK's APIError family and transport errors
        result["latency_ms"] = int((time.perf_counter() - started) * 1000)
        message = getattr(e, "message", None) or str(e)
        result["error"] = f"{type(e).__name__}: {message}"[:500]
    # How often this call waited out a 429 (its time is not in latency_ms).
    result["rate_limit_waits"] = waits
    return result
