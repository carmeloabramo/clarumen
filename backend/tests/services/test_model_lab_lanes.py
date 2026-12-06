"""Model lab "compare makers" batches and production-shaped lab calls.

No network. Covers:
- every suite prompt kind has a size class; presets are valid OpenRouter ids;
- each lane runs its model for the case's class; shared models run once;
- lab calls are shaped like production (request_options + the kind's effort,
  thinking blocks skipped, billed cost) and use the LAB key, never production's;
- the batch request accepts exactly one of models / lanes.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.agents import is_openrouter_slug
from app.api.model_lab import BatchIn
from app.config import settings
from app.services import model_lab, model_lab_suite
from app.services.model_classes import (
    MAKER_PRESETS,
    PROMPT_CLASS,
    SIZE_CLASSES,
    class_for,
)

LAB_KEY = "sk-or-v1-lab"
PROD_KEY = "sk-or-v1-prod"


@pytest.fixture
def lab(monkeypatch):
    monkeypatch.setattr(settings, "openrouter_api_key", LAB_KEY)
    monkeypatch.setattr(settings, "openrouter_llm_api_key", PROD_KEY)
    monkeypatch.setattr(settings, "openrouter_base_url", "https://eu.openrouter.ai/api/v1")


# ── classes and presets ──────────────────────────────────────────────────────


def test_every_suite_kind_has_a_class() -> None:
    suite = model_lab_suite.load_suite()
    missing = {c.kind for c in suite.cases} - PROMPT_CLASS.keys()
    assert not missing, f"give these prompt kinds a size class: {sorted(missing)}"


def test_class_for_override_table_and_default() -> None:
    assert class_for("safety_distress") == "small"
    assert class_for("assessment") == "large"
    assert class_for("coach_extractor", {"coach_extractor": "medium"}) == "medium"
    assert class_for("coach_extractor", {"coach_extractor": "huge"}) == "small"
    # A kind without a class never silently gets the smallest model.
    assert class_for("some_new_kind") == "medium"
    assert class_for(None) == "medium"


def test_presets_are_complete_and_valid() -> None:
    labels = [p["label"] for p in MAKER_PRESETS]
    assert len(set(labels)) == len(labels)
    for p in MAKER_PRESETS:
        for size in SIZE_CLASSES:
            assert is_openrouter_slug(p[size]), (p["label"], size)
    assert MAKER_PRESETS[0]["label"] == "Production today"


# ── columns ──────────────────────────────────────────────────────────────────

_LANES = [
    {"label": "A", "small": "a/s", "medium": "a/m", "large": "a/l"},
    {"label": "B", "small": "b/s", "medium": "b/m", "large": "b/l"},
]


def test_plan_columns_models_batch() -> None:
    cols = model_lab_suite.plan_columns(["x/1", "y/2"], None, "tailoring")
    assert cols == [{"model": "x/1", "model_id": "x/1"}, {"model": "y/2", "model_id": "y/2"}]


def test_plan_columns_lanes_follow_the_class() -> None:
    small = model_lab_suite.plan_columns(["A", "B"], _LANES, "safety_distress")
    assert [c["model_id"] for c in small] == ["a/s", "b/s"]
    assert [c["model"] for c in small] == ["A", "B"]
    large = model_lab_suite.plan_columns(["A", "B"], _LANES, "assessment")
    assert [c["model_id"] for c in large] == ["a/l", "b/l"]
    moved = model_lab_suite.plan_columns(["A", "B"], _LANES, "safety_distress", {
        "safety_distress": "medium"})
    assert {c["size_class"] for c in moved} == {"medium"}


def test_run_columns_calls_a_shared_model_once(monkeypatch) -> None:
    seen: list[tuple[str, str | None]] = []

    async def fake(client, model, system, messages, *, max_tokens, effort, temperature=None):
        seen.append((model, effort))
        return {"model": model, "output": f"out {model}", "error": None, "cost_usd": 0.01}

    monkeypatch.setattr(model_lab, "run_like_prod", fake)
    cols = [
        {"model": "A", "model_id": "shared/m", "size_class": "small"},
        {"model": "B", "model_id": "shared/m", "size_class": "small"},
        {"model": "C", "model_id": "other/m", "size_class": "small"},
    ]
    built = model_lab_suite.Built(system=["s"], messages=[{"role": "user", "content": "u"}],
                                  max_tokens=100)
    out = asyncio.run(model_lab_suite.run_columns(None, cols, built, effort="low",
                                                  temperature=None))
    assert sorted(seen) == [("other/m", "low"), ("shared/m", "low")]
    assert [r["model"] for r in out] == ["A", "B", "C"]
    assert [r["model_id"] for r in out] == ["shared/m", "shared/m", "other/m"]
    assert out[0]["output"] == "out shared/m" and out[0] is not out[1]


# ── production-shaped call ───────────────────────────────────────────────────


class _FakeClient:
    def __init__(self, reply=None, error: Exception | None = None):
        self.sent: list[dict] = []
        self._reply = reply
        self._error = error
        self.messages = self

    async def create(self, **kw):
        self.sent.append(kw)
        if self._error:
            raise self._error
        return self._reply


def _reply(blocks, *, cost=0.0003, stop="end_turn"):
    usage = SimpleNamespace(input_tokens=10, output_tokens=20, cache_read_input_tokens=100,
                            cache_creation_input_tokens=5, cost=cost)
    return SimpleNamespace(content=blocks, usage=usage, stop_reason=stop)


def test_run_like_prod_sends_the_production_request_shape() -> None:
    client = _FakeClient(_reply([SimpleNamespace(type="thinking"),
                                 SimpleNamespace(type="text", text="answer")]))
    r = asyncio.run(model_lab.run_like_prod(
        client, "mistralai/mistral-small-2603", ["prompt", "context"],
        [{"role": "user", "content": "u"}], max_tokens=60, effort=None, temperature=0.2,
    ))
    sent = client.sent[0]
    # Non-Claude, thinking off: effort low, no thinking key, token floor.
    assert "thinking" not in sent and sent["output_config"] == {"effort": "low"}
    assert sent["max_tokens"] >= 2048
    assert sent["system"][-1]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in sent["system"][0]
    assert sent["temperature"] == 0.2
    assert not {"user", "metadata", "extra_body"} & sent.keys()
    assert r["output"] == "answer" and r["error"] is None
    assert r["cost_usd"] == 0.0003
    assert r["prompt_tokens"] == 115 and r["cached_tokens"] == 100
    assert r["completion_tokens"] == 20 and r["stop_reason"] == "end_turn"


def test_run_like_prod_uses_the_kind_effort_and_drops_temperature() -> None:
    client = _FakeClient(_reply([SimpleNamespace(type="text", text="ok")]))
    asyncio.run(model_lab.run_like_prod(
        client, "anthropic/claude-opus-4.6", ["p"], [{"role": "user", "content": "u"}],
        max_tokens=4000, effort="medium", temperature=0.5,
    ))
    sent = client.sent[0]
    assert sent["thinking"] == {"type": "adaptive"}
    assert sent["output_config"] == {"effort": "medium"}
    # Adaptive thinking only takes the default temperature.
    assert "temperature" not in sent
    assert sent["max_tokens"] == 4000


def test_run_like_prod_reports_empty_reply_and_errors() -> None:
    empty = asyncio.run(model_lab.run_like_prod(
        _FakeClient(_reply([SimpleNamespace(type="thinking")], stop="max_tokens")),
        "openai/gpt-6-luna", ["p"], [{"role": "user", "content": "u"}],
        max_tokens=60, effort=None,
    ))
    assert empty["output"] == "" and "max_tokens" in empty["error"]
    assert empty["cost_usd"] == 0.0003  # billed even when empty

    failed = asyncio.run(model_lab.run_like_prod(
        _FakeClient(error=RuntimeError("boom")), "x/y", ["p"],
        [{"role": "user", "content": "u"}], max_tokens=60, effort=None,
    ))
    assert failed["error"] == "RuntimeError: boom" and failed["output"] is None
    assert failed["latency_ms"] is not None


def test_prod_client_uses_the_lab_key_never_production(lab, monkeypatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-REAL")
    client = model_lab.new_prod_client()
    assert str(client.base_url).rstrip("/") == "https://eu.openrouter.ai/api"
    assert client.auth_headers == {"Authorization": f"Bearer {LAB_KEY}"}
    assert client.api_key is None
    assert client.max_retries == 0


def test_prod_client_refuses_a_non_eu_url(lab, monkeypatch) -> None:
    monkeypatch.setattr(settings, "openrouter_base_url", "https://openrouter.ai/api/v1")
    with pytest.raises(model_lab.LabNotConfigured):
        model_lab.new_prod_client()


def test_prod_client_needs_the_lab_key(lab, monkeypatch) -> None:
    monkeypatch.setattr(settings, "openrouter_api_key", "")
    with pytest.raises(model_lab.LabNotConfigured):
        model_lab.new_prod_client()


# ── request validation ───────────────────────────────────────────────────────


def _lane(label="A", **kw):
    return {"label": label, "small": "a/s", "medium": "a/m", "large": "a/l", **kw}


@pytest.mark.parametrize(
    "body",
    [
        {},  # neither
        {"models": ["a/b"], "lanes": [_lane()]},  # both
        {"lanes": [_lane("A"), _lane("A")]},  # duplicate labels
        {"lanes": [_lane(small="not-a-slug")]},
        {"lanes": [_lane()], "class_overrides": {"tailoring": "huge"}},
        {"lanes": [_lane(str(i)) for i in range(6)]},  # more than 5 makers
    ],
)
def test_batch_in_rejects(body) -> None:
    with pytest.raises(ValidationError):
        BatchIn(**body)


def test_batch_in_accepts_lanes_and_models() -> None:
    b = BatchIn(lanes=[_lane("A"), _lane("B")], class_overrides={"tailoring": "large"})
    assert [x.label for x in b.lanes] == ["A", "B"]
    assert BatchIn(models=["a/b", "c/d"]).models == ["a/b", "c/d"]


def test_batch_in_strips_labels_and_rejects_blank_or_unknown() -> None:
    assert BatchIn(lanes=[_lane("  A  ")]).lanes[0].label == "A"
    with pytest.raises(ValidationError):
        BatchIn(lanes=[_lane("   ")])
    with pytest.raises(ValidationError):
        BatchIn(lanes=[_lane()], class_overrides={"tailorign": "large"})


def test_summary_handles_old_rows_without_a_class() -> None:
    from datetime import UTC, datetime
    from uuid import uuid4

    from app.api.model_lab import _summarise

    now = datetime.now(UTC)
    batch = SimpleNamespace(id=uuid4(), models=["x/1"], lanes=None, class_overrides=None,
                            status="done", updated_at=now, created_at=now, finished_at=now,
                            case_ids=["c1"])
    run = SimpleNamespace(preferred_model=None, results=[
        {"model": "x/1", "output": "o", "error": None, "latency_ms": 50, "cost_usd": 0.01,
         "checks": [{"ok": True}]},
    ])
    s = _summarise(batch, [run])
    assert s.per_model[0].per_class == {}
    assert s.per_model[0].cost_usd == pytest.approx(0.01)
    assert s.lanes is None


# ── rate limits (429) ────────────────────────────────────────────────────────


class _RateLimited(Exception):
    status_code = 429

    def __init__(self, body=None, headers=None):
        super().__init__("Rate limit exceeded")
        self.message = "Rate limit exceeded"
        self.body = body
        self.response = SimpleNamespace(headers=headers or {})


class _FlakyClient(_FakeClient):
    def __init__(self, failures: int, reply):
        super().__init__(reply)
        self._failures = failures

    async def create(self, **kw):
        self.sent.append(kw)
        if self._failures:
            self._failures -= 1
            raise _RateLimited(body={"error": {"metadata": {"headers": {
                "X-RateLimit-Reset": "1000000"}}}})
        return self._reply


def test_rate_limit_wait_reads_openrouter_reset_and_retry_after() -> None:
    body = {"type": "error", "error": {"message": "x"},
            "metadata": {"headers": {"X-RateLimit-Limit": "20", "X-RateLimit-Reset": "61000"}}}
    assert model_lab.rate_limit_wait_s(_RateLimited(body), now_ms=50_000) == pytest.approx(11.5)
    assert model_lab.rate_limit_wait_s(_RateLimited(headers={"retry-after": "7"})) == 7.0
    assert model_lab.rate_limit_wait_s(_RateLimited()) == 20.0  # nothing to go on
    far = {"X-RateLimit-Reset": str(10**12)}
    assert model_lab.rate_limit_wait_s(_RateLimited(far), now_ms=0) == 65.0  # capped


def test_run_like_prod_waits_out_a_429_and_retries(monkeypatch) -> None:
    waited: list[float] = []

    async def no_sleep(s):
        waited.append(s)

    monkeypatch.setattr(model_lab, "_sleep", no_sleep)
    client = _FlakyClient(2, _reply([SimpleNamespace(type="text", text="ok")]))
    r = asyncio.run(model_lab.run_like_prod(
        client, "openai/gpt-6-luna", ["p"], [{"role": "user", "content": "u"}],
        max_tokens=60, effort=None,
    ))
    assert r["output"] == "ok" and r["error"] is None
    assert len(client.sent) == 3 and len(waited) == 2
    assert r["rate_limit_waits"] == 2


def test_run_like_prod_gives_up_after_the_retry_limit(monkeypatch) -> None:
    async def no_sleep(s):
        return None

    monkeypatch.setattr(model_lab, "_sleep", no_sleep)
    client = _FlakyClient(99, _reply([SimpleNamespace(type="text", text="ok")]))
    r = asyncio.run(model_lab.run_like_prod(
        client, "x/y", ["p"], [{"role": "user", "content": "u"}], max_tokens=60, effort=None,
    ))
    assert len(client.sent) == model_lab.RATE_LIMIT_RETRIES + 1
    assert r["error"].startswith("_RateLimited") and r["output"] is None
    assert r["rate_limit_waits"] == model_lab.RATE_LIMIT_RETRIES


def test_other_errors_are_not_retried(monkeypatch) -> None:
    client = _FakeClient(error=RuntimeError("boom"))
    r = asyncio.run(model_lab.run_like_prod(
        client, "x/y", ["p"], [{"role": "user", "content": "u"}], max_tokens=60, effort=None,
    ))
    assert len(client.sent) == 1 and r["rate_limit_waits"] == 0
