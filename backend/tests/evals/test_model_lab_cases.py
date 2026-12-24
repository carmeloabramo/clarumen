"""Run the Model lab cases (app/model_lab_fixtures/cases.yaml) as evals,
through OpenRouter, against any model.

One case set, two runners: the same YAML drives Admin -> Model lab -> Test
suites and this pytest gate, so a model swap or a prompt bump is checked
the same way in both places.

    OPENROUTER_API_KEY=... EVAL_MODELS=anthropic/claude-haiku-4.5 \\
        pytest -m eval tests/evals/test_model_lab_cases.py

    EVAL_MODELS    comma-separated OpenRouter model ids (required)
    EVAL_KINDS     optional comma-separated prompt kinds to run (default: all)
    EVAL_CASES     optional comma-separated case ids, or id prefixes ending in *
    EVAL_EFFORT    optional thinking effort (low/medium/high). Unset = thinking
                   off, as production runs a kind with no thinking_effort. Set it
                   to the kind's value in Admin -> Prompts when it has one.
    EVAL_GATE_MIGRATION
                   optional audit migration file name (e.g. 0287_x.py). Runs the
                   cases of that migration's kind (plus EVAL_KINDS) twice, on
                   the body before and after it, and writes
                   tests/evals/results/<migration stem>.json: the file the
                   eval gate (tests/test_prompt_eval_gate.py) requires before a
                   prompt edit can be signed off.

Requests are shaped like production (`model_lab.run_like_prod`). Plain chat
calls leave a reasoning model's thinking on, and it can use up a classifier's
60-token limit before it answers.

Prompt text comes from the migration files (tests/evals/prompt_bodies.py),
not a database, so this tests what `alembic upgrade head` ships. Kinds whose
body no audit or seed migration holds as a plain literal are skipped here:
run those from Model lab, which reads the live DB.
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest

from app.services import model_lab, model_lab_suite
from tests.evals.prompt_bodies import (
    ALEMBIC_DIR,
    PromptBodyError,
    body_before,
    latest_db_body,
    migration_kind,
    module_constants,
)

pytestmark = [pytest.mark.eval, pytest.mark.openrouter_ok]

_MODELS = [m.strip() for m in os.environ.get("EVAL_MODELS", "").split(",") if m.strip()]
_KINDS = {k.strip() for k in os.environ.get("EVAL_KINDS", "").split(",") if k.strip()}
_CASE_FILTER = [c.strip() for c in os.environ.get("EVAL_CASES", "").split(",") if c.strip()]
_EFFORT = os.environ.get("EVAL_EFFORT", "").strip() or None
_GATE_MIGRATION = os.environ.get("EVAL_GATE_MIGRATION", "").strip()
_GATE_KIND = migration_kind(_GATE_MIGRATION) if _GATE_MIGRATION else None
RESULTS_DIR = pathlib.Path(__file__).parent / "results"

# One row per (case, model, side) for the gate file; written at session end.
_GATE_ROWS: list[dict[str, Any]] = []


def _wanted(case: model_lab_suite.Case) -> bool:
    if _GATE_KIND:
        # Gate run: every case that exercises the gated kind, plus any
        # EVAL_KINDS given explicitly; nothing else.
        if _GATE_KIND in model_lab_suite.kinds_exercised(case):
            return True
        if not _KINDS:
            return False
    case_id = case.id
    # Any kind in the request counts: EVAL_KINDS=coach_playback_addendum runs
    # the playback coach turns.
    if _KINDS and not (_KINDS & model_lab_suite.kinds_exercised(case)):
        return False
    if not _CASE_FILTER:
        return True
    return any(
        case_id.startswith(f[:-1]) if f.endswith("*") else case_id == f for f in _CASE_FILTER
    )


_SUITE = model_lab_suite.load_suite()
_SIDES = ["before", "after"] if _GATE_MIGRATION else ["after"]
_PARAMS = [
    pytest.param(
        case.id, model, side, id=f"{case.id}[{model}]" + (f"[{side}]" if _GATE_MIGRATION else "")
    )
    for case in _SUITE.cases
    if _wanted(case)
    for model in (_MODELS or ["(set EVAL_MODELS)"])
    for side in _SIDES
]


def _prompt_from_migrations(_db: object, kind: str) -> str:
    try:
        return latest_db_body(kind)
    except PromptBodyError as e:
        pytest.skip(f"{kind}: {e} - run this case from Model lab instead")


def _prompt_before_gate(_db: object, kind: str) -> str:
    """Body before the gate migration for its kind; head body for any other
    kind (the migration did not change those)."""
    if kind != _GATE_KIND:
        return _prompt_from_migrations(_db, kind)
    try:
        return body_before(kind, _GATE_MIGRATION)
    except PromptBodyError as e:
        pytest.skip(f"{kind}: {e}")


@pytest.fixture(scope="session", autouse=True)
def _write_gate_file() -> Iterator[None]:
    yield
    if not _GATE_MIGRATION or not _GATE_ROWS:
        return
    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{pathlib.Path(_GATE_MIGRATION).stem}.json"
    payload = {
        "migration": _GATE_MIGRATION,
        "kind": _GATE_KIND,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "runs": sorted(_GATE_ROWS, key=lambda r: (r["model"], r["case_id"], r["side"])),
        # Fill by hand if the "after" pass count is below "before" (why it
        # is acceptable), or set "waiver" when no case can exercise the kind.
        "regression_note": "",
    }
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


@pytest.mark.parametrize(("case_id", "model", "side"), _PARAMS)
def test_case(case_id: str, model: str, side: str, monkeypatch: pytest.MonkeyPatch) -> None:
    if not _MODELS:
        pytest.skip("EVAL_MODELS is not set")
    if _GATE_MIGRATION:
        head = latest_db_body(_GATE_KIND)  # type: ignore[arg-type]
        assert head == _gate_body(), (
            f"{_GATE_MIGRATION} is not the newest migration for {_GATE_KIND!r}; gate the newest one"
        )
    case = _SUITE.case(case_id)
    assert case is not None
    resolver = _prompt_before_gate if side == "before" else _prompt_from_migrations
    monkeypatch.setattr(model_lab_suite, "get_prompt", resolver)
    built = model_lab_suite.build_case(None, case, _SUITE)  # type: ignore[arg-type]

    async def go() -> dict:
        async with model_lab.new_prod_client() as client:
            return await model_lab.run_like_prod(
                client,
                model,
                built.system,
                built.messages,
                max_tokens=built.max_tokens,
                effort=_EFFORT,
            )

    result = asyncio.run(go())
    assert result["error"] is None, f"{model} call failed: {result['error']}"
    checks = model_lab_suite.evaluate_checks(case.checks, result["output"])
    failed = [c for c in checks if not c["ok"]]
    if _GATE_MIGRATION:
        _GATE_ROWS.append(
            {
                "case_id": case_id,
                "case_kind": case.kind,
                "exercises": sorted(model_lab_suite.kinds_exercised(case)),
                "model": model,
                "side": side,
                "effort": _EFFORT,
                "passed": not failed,
                "failed_checks": [c["label"] for c in failed],
                "cost_usd": result.get("cost_usd"),
            }
        )
    if side == "before":
        return  # reference run: recorded, never fails the session
    assert not failed, (
        f"{case_id} on {model}: "
        + "; ".join(f"{c['label']}: {c['detail']}" for c in failed)
        + f"\n--- output (first 600 chars) ---\n{(result['output'] or '')[:600]}"
    )


def _gate_body() -> str:
    src = (ALEMBIC_DIR / _GATE_MIGRATION).read_text(encoding="utf-8")
    body = module_constants(src, ("_NEW_CONTENT",)).get("_NEW_CONTENT")
    assert isinstance(body, str), f"{_GATE_MIGRATION}: _NEW_CONTENT is not a string literal"
    return body
