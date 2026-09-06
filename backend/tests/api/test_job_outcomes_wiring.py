"""AST wiring guards for the outcome record (plan Step 1, migration 0201).

House style (see ``test_coach_commitments.py``): no TestClient, no DB — pin
the shape of the handlers so the three things that matter cannot silently
drop out of a refactor:

- both write paths validate through ``validate_outcome`` (one table);
- a free-text note passes ``injection_filter.scan`` (it reaches the coach
  in Step 4);
- ``track`` runs AFTER ``db.commit()`` (docs/10 analytics contract), and
  ``JobOut.from_model`` exposes the four outcome fields plus ``rejected_at``
  (write-only for two years).
"""

from __future__ import annotations

import ast
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_JOBS_TREE = ast.parse((_BACKEND / "app" / "api" / "jobs.py").read_text(encoding="utf-8"))


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _call_names_in_order(fn: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else (
            func.attr if isinstance(func, ast.Attribute) else None
        )
        if name:
            names.append((node.lineno, name))  # type: ignore[arg-type]
    return [n for _, n in sorted(names)]  # type: ignore[misc]


def _calls(fn: ast.AST, callee: str) -> bool:
    return callee in _call_names_in_order(fn)


def test_update_status_validates_filters_and_tracks_after_commit() -> None:
    fn = _find_function(_JOBS_TREE, "update_status")
    calls = _call_names_in_order(fn)
    assert "validate_outcome" in calls, "status PATCH must validate the reason pairing"
    assert "_flag_outcome_note" in calls, "the note must pass the injection filter"
    assert "commit" in calls and "track" in calls
    assert calls.index("commit") < calls.index("track"), (
        "analytics must run after db.commit() (docs/10-conventions.md)"
    )


def test_set_outcome_exists_and_shares_the_same_seams() -> None:
    fn = _find_function(_JOBS_TREE, "set_outcome")
    calls = _call_names_in_order(fn)
    for callee in ("validate_outcome", "_flag_outcome_note", "commit", "track"):
        assert callee in calls, f"set_outcome must call {callee}"
    assert calls.index("commit") < calls.index("track")


def test_set_outcome_refuses_non_terminal_jobs_with_409() -> None:
    fn = _find_function(_JOBS_TREE, "set_outcome")
    codes = {
        kw.value.value
        for node in ast.walk(fn)
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", None) == "HTTPException"
        for kw in node.keywords
        if kw.arg == "status_code" and isinstance(kw.value, ast.Constant)
    }
    assert 409 in codes, "recording an outcome on an open job must 409"
    assert _calls(fn, "is_terminal")


def test_flag_helper_uses_the_injection_filter() -> None:
    fn = _find_function(_JOBS_TREE, "_flag_outcome_note")
    assert _calls(fn, "scan") and _calls(fn, "flag")


def test_jobout_exposes_the_outcome_record() -> None:
    fn = _find_function(_JOBS_TREE, "from_model")
    kwargs = {
        kw.arg
        for node in ast.walk(fn)
        if isinstance(node, ast.Call)
        for kw in node.keywords
    }
    for field in (
        "rejected_at",
        "outcome_reason",
        "pass_driver",
        "outcome_note",
        "outcome_recorded_at",
    ):
        assert field in kwargs, f"JobOut.from_model must pass {field}"


def test_a_real_move_clears_the_previous_outcome() -> None:
    fn = _find_function(_JOBS_TREE, "update_status")
    assert _calls(fn, "_clear_outcome"), (
        "a job that leaves a terminal column must lose its stale outcome"
    )
