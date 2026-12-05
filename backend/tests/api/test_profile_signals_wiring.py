"""AST wiring guards for the cross-tab learning ledger (migration 0226).

House style: no TestClient, no DB. Pins that each feature stages its signal
BEFORE the commit that ends its request (the recorder never commits), so a
refactor can't quietly drop a tab out of the loop. Behaviour is covered against
real Postgres in tests/integration/test_profile_signals_pg.py.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_APP = Path(__file__).resolve().parents[2] / "app"


def _fn(rel: str, name: str) -> ast.FunctionDef:
    tree = ast.parse((_APP / rel).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} not found in {rel}")


def _calls(fn: ast.AST) -> list[str]:
    out: list[tuple[int, int, str]] = []
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else getattr(f, "attr", None)
            if name:
                out.append((node.lineno, node.col_offset, name))
    return [n for *_, n in sorted(out)]


@pytest.mark.parametrize(
    ("rel", "handler", "recorder"),
    [
        ("api/jobs.py", "update_status", "_record_outcome_signal"),
        ("api/jobs.py", "set_outcome", "_record_outcome_signal"),
        ("api/jobs.py", "update_tailored_cv", "record_edit"),
        ("api/jobs.py", "update_cover_letter", "record_edit"),
        ("api/mock_interview.py", "submit_answer", "_record_completed_signal"),
        ("api/coach.py", "reject_proposal", "record"),
    ],
)
def test_signal_is_staged_before_commit(rel: str, handler: str, recorder: str) -> None:
    calls = _calls(_fn(rel, handler))
    assert recorder in calls, f"{handler} must record a profile signal"
    assert "commit" in calls
    assert calls.index(recorder) < calls.index("commit"), (
        f"{handler}: the signal must be staged before db.commit()"
    )


def test_assessment_runner_records_gaps_on_success() -> None:
    calls = _calls(_fn("services/assessment_runner.py", "run_to_terminal"))
    assert "_record_gap_signal" in calls
    # The runner never commits (the worker does); the signal rides that commit.
    assert "commit" not in calls


@pytest.mark.parametrize(
    ("handler", "kind"),
    [
        ("tailor", "tailored_cv_edited"),
        ("condense_tailored_cv", "tailored_cv_edited"),
        ("gen_cover_letter", "cover_letter_edited"),
    ],
)
def test_ai_rewrites_seal_the_pending_edit(handler: str, kind: str) -> None:
    fn = _fn("api/jobs.py", handler)
    src = ast.unparse(fn)
    assert "seal_pending_edit" in src and kind in src, (
        f"{handler} regenerates the document; without sealing, the regeneration "
        "would read as a user edit"
    )


def test_recorder_never_commits() -> None:
    src = (_APP / "services" / "profile_signals.py").read_text(encoding="utf-8")
    assert ".commit(" not in src
    assert "begin_nested" in src, "a failed signal write must not poison the caller"
