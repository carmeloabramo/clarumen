"""Eval gate for prompt edits (2026-12-09 ADR, Phase 1 of the eval-driven
prompts plan).

From migration 0287 on, an edit to an existing prompt kind needs two things:
the owner's sign-off (`_SIGNED_OFF_PROMPT_EDITS`, see
tests/api/test_cv_provenance_wiring.py) and a committed eval result file,
`tests/evals/results/<migration stem>.json`, written by

    OPENROUTER_API_KEY=... EVAL_MODELS=<openrouter id> \\
      EVAL_GATE_MIGRATION=<migration file> \\
      pytest -m eval tests/evals/test_model_lab_cases.py

The file holds every Model lab case of that kind run on the body before and
after the migration. The rule: per model, the new body passes at least as
many cases as the old one, or `regression_note` says why the drop is
accepted. A kind with no case at all needs `waiver` (why it ships untested);
the waiver is visible in review, which is the point.

Sign-offs up to 0286 predate the gate and are not checked.
"""

from __future__ import annotations

import json
import pathlib
from collections import defaultdict
from typing import Any

import pytest

from app.services import model_lab_suite
from tests.api.test_cv_provenance_wiring import _SIGNED_OFF_PROMPT_EDITS

EVAL_GATE_FROM = 287
RESULTS_DIR = pathlib.Path(__file__).parent / "evals" / "results"


def gate_problems(payload: dict[str, Any], migration: str, kind: str) -> list[str]:
    """Everything wrong with one eval gate file. Empty list = gate passes."""
    problems: list[str] = []
    if payload.get("migration") != migration:
        problems.append(f"migration is {payload.get('migration')!r}, expected {migration!r}")
    if payload.get("kind") != kind:
        problems.append(f"kind is {payload.get('kind')!r}, expected {kind!r}")
    runs = payload.get("runs") or []
    # `exercises` (every kind in the case's request) counts a coach_system case
    # run with an addendum towards that addendum; older rows fall back to
    # the case's own kind.
    own = [r for r in runs if kind in r.get("exercises", [r.get("case_kind")])]
    waiver = str(payload.get("waiver") or "").strip()
    if not own:
        if not waiver:
            problems.append(f"no run of a {kind!r} case and no waiver")
        return problems

    passed: dict[str, dict[str, int]] = defaultdict(lambda: {"before": 0, "after": 0})
    sides: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for r in own:
        side = r.get("side")
        if side not in ("before", "after"):
            problems.append(f"run {r.get('case_id')!r} has side {side!r}")
            continue
        sides[r["model"]].add((r["case_id"], side))
        if r.get("passed"):
            passed[r["model"]][side] += 1
    for model, seen in sides.items():
        cases = {c for c, _ in seen}
        missing = sorted(c for c in cases if {(c, "before"), (c, "after")} - seen)
        if missing:
            problems.append(f"{model}: cases without both sides: {', '.join(missing)}")
        before, after = passed[model]["before"], passed[model]["after"]
        if after < before and not str(payload.get("regression_note") or "").strip():
            problems.append(
                f"{model}: {after} cases pass after vs {before} before, and no regression_note"
            )
    return problems


def _gated_edits() -> list[tuple[str, str]]:
    return sorted((m, k) for m, k in _SIGNED_OFF_PROMPT_EDITS if int(m[:4]) >= EVAL_GATE_FROM)


@pytest.mark.parametrize(
    ("migration", "kind"),
    _gated_edits() or [pytest.param("", "", marks=pytest.mark.skip(reason="no gated edits yet"))],
)
def test_signed_off_prompt_edit_has_passing_eval_file(migration: str, kind: str) -> None:
    path = RESULTS_DIR / f"{pathlib.Path(migration).stem}.json"
    assert path.is_file(), (
        f"{migration} edits {kind!r} but {path.relative_to(RESULTS_DIR.parents[1])} is missing. "
        f"Run: EVAL_GATE_MIGRATION={migration} EVAL_MODELS=<model> "
        "pytest -m eval tests/evals/test_model_lab_cases.py"
    )
    problems = gate_problems(json.loads(path.read_text(encoding="utf-8")), migration, kind)
    assert not problems, f"{path.name}: " + "; ".join(problems)


def test_every_results_file_names_a_known_case() -> None:
    known = {c.id for c in model_lab_suite.load_suite().cases}
    for path in RESULTS_DIR.glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        unknown = {r["case_id"] for r in payload.get("runs", [])} - known
        assert not unknown, f"{path.name}: unknown case ids {sorted(unknown)}"


# ---------------------------------------------------------------- validator


def _run(case: str, side: str, passed: bool, model: str = "m", kind: str = "k") -> dict[str, Any]:
    return {"case_id": case, "case_kind": kind, "model": model, "side": side, "passed": passed}


def _payload(runs: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {"migration": "0300_x.py", "kind": "k", "runs": runs, **extra}


def test_gate_passes_when_after_matches_or_beats_before() -> None:
    runs = [
        _run("a", "before", False),
        _run("a", "after", True),
        _run("b", "before", True),
        _run("b", "after", True),
    ]
    assert gate_problems(_payload(runs), "0300_x.py", "k") == []


def test_gate_fails_on_regression_without_note() -> None:
    runs = [_run("a", "before", True), _run("a", "after", False)]
    [problem] = gate_problems(_payload(runs), "0300_x.py", "k")
    assert "0 cases pass after vs 1 before" in problem


def test_regression_note_accepts_the_drop() -> None:
    runs = [_run("a", "before", True), _run("a", "after", False)]
    assert gate_problems(_payload(runs, regression_note="case a was wrong"), "0300_x.py", "k") == []


def test_no_case_of_the_kind_needs_a_waiver() -> None:
    other = [_run("a", "before", True, kind="other"), _run("a", "after", True, kind="other")]
    assert gate_problems(_payload(other), "0300_x.py", "k") == [
        "no run of a 'k' case and no waiver"
    ]
    assert (
        gate_problems(_payload(other, waiver="addendum: Phase 2 adds cases"), "0300_x.py", "k")
        == []
    )


def test_one_sided_case_and_wrong_header_are_reported() -> None:
    runs = [_run("a", "after", True)]
    problems = gate_problems(_payload(runs, migration="0299_y.py"), "0300_x.py", "k")
    assert any("migration is '0299_y.py'" in p for p in problems)
    assert any("without both sides: a" in p for p in problems)


def test_case_counts_for_every_kind_it_exercises() -> None:
    runs = [
        {**_run("a", side, True, kind="coach_system"), "exercises": ["coach_system", "k"]}
        for side in ("before", "after")
    ]
    assert gate_problems(_payload(runs), "0300_x.py", "k") == []


def test_models_are_judged_separately() -> None:
    runs = [
        _run("a", "before", True, model="m1"),
        _run("a", "after", True, model="m1"),
        _run("a", "before", True, model="m2"),
        _run("a", "after", False, model="m2"),
    ]
    [problem] = gate_problems(_payload(runs), "0300_x.py", "k")
    assert problem.startswith("m2:")
