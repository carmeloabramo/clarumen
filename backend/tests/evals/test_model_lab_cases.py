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

Prompt text comes from the migration files (tests/evals/prompt_bodies.py),
not a database, so this tests what `alembic upgrade head` ships. Kinds with
no audit migration (seed-era prompts) are skipped here: run those from
Model lab, which reads the live DB.
"""
from __future__ import annotations

import asyncio
import os

import pytest

from app.services import model_lab, model_lab_suite
from tests.evals.prompt_bodies import PromptBodyError, latest_db_body

pytestmark = [pytest.mark.eval, pytest.mark.openrouter_ok]

_MODELS = [m.strip() for m in os.environ.get("EVAL_MODELS", "").split(",") if m.strip()]
_KINDS = {k.strip() for k in os.environ.get("EVAL_KINDS", "").split(",") if k.strip()}
_CASE_FILTER = [c.strip() for c in os.environ.get("EVAL_CASES", "").split(",") if c.strip()]


def _wanted(case_id: str, kind: str) -> bool:
    if _KINDS and kind not in _KINDS:
        return False
    if not _CASE_FILTER:
        return True
    return any(
        case_id.startswith(f[:-1]) if f.endswith("*") else case_id == f for f in _CASE_FILTER
    )


_SUITE = model_lab_suite.load_suite()
_PARAMS = [
    pytest.param(case.id, model, id=f"{case.id}[{model}]")
    for case in _SUITE.cases
    if _wanted(case.id, case.kind)
    for model in (_MODELS or ["(set EVAL_MODELS)"])
]


def _prompt_from_migrations(_db: object, kind: str) -> str:
    try:
        return latest_db_body(kind)
    except PromptBodyError as e:
        pytest.skip(f"{kind}: {e} - run this case from Model lab instead")


@pytest.mark.parametrize(("case_id", "model"), _PARAMS)
def test_case(case_id: str, model: str, monkeypatch: pytest.MonkeyPatch) -> None:
    if not _MODELS:
        pytest.skip("EVAL_MODELS is not set")
    case = _SUITE.case(case_id)
    assert case is not None
    monkeypatch.setattr(model_lab_suite, "get_prompt", _prompt_from_migrations)
    built = model_lab_suite.build_case(None, case, _SUITE)  # type: ignore[arg-type]

    async def go() -> dict:
        async with model_lab.new_client() as client:
            [result] = await model_lab.run_messages(
                client, [model], built.chat_messages(), max_tokens=built.max_tokens
            )
            return result

    result = asyncio.run(go())
    assert result["error"] is None, f"{model} call failed: {result['error']}"
    checks = model_lab_suite.evaluate_checks(case.checks, result["output"])
    failed = [c for c in checks if not c["ok"]]
    assert not failed, (
        f"{case_id} on {model}: "
        + "; ".join(f"{c['label']}: {c['detail']}" for c in failed)
        + f"\n--- output (first 600 chars) ---\n{(result['output'] or '')[:600]}"
    )
