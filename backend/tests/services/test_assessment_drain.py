"""Guards on the assessment chain-drain (2026-06-06 stuck-assessment
incident: 5 of 15 burst-added jobs parked at `pending` forever — the
concurrency cap left them there and nothing re-fired them; the UI's
pending state had no escape button).

House AST/structure pattern: pin the wiring that made the incident
possible when absent.
"""
from __future__ import annotations

import ast
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_RUNNER_SRC = (_BACKEND / "app" / "services" / "assessment_runner.py").read_text(
    encoding="utf-8"
)
_JOBS_SRC = (_BACKEND / "app" / "api" / "jobs.py").read_text(encoding="utf-8")
_VIEW_SRC = (
    _BACKEND.parent / "frontend" / "src" / "components" / "AssessmentView.tsx"
).read_text(encoding="utf-8")


def _fn(src: str, name: str) -> ast.FunctionDef:
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def test_fire_assessment_drains_parked_pending() -> None:
    """The worker loop must continue past its first job: after a
    terminal state it picks up the oldest parked pending row. Without
    this, a burst beyond the concurrency cap strands rows at pending."""
    fn = _fn(_RUNNER_SRC, "fire_assessment")
    src = ast.unparse(fn)
    assert "_next_pending_id" in src and "while" in src, (
        "fire_assessment lost its chain-drain loop — burst-added jobs "
        "beyond the concurrency cap will park at pending forever "
        "(2026-06-06 incident)."
    )


def test_process_one_outcomes_cover_the_chain_contract() -> None:
    src = ast.unparse(_fn(_RUNNER_SRC, "_process_one"))
    for outcome in ("'terminal'", "'parked'", "'skipped'"):
        assert outcome in src, f"_process_one no longer returns {outcome}"


def test_assess_endpoint_rejects_running() -> None:
    """POST /jobs/{id}/assess must 409 on a live run — an unconditional
    pending reset would double-fire the Opus call."""
    src = ast.unparse(_fn(_JOBS_SRC, "assess"))
    assert '== \'running\'' in src.replace('"', "'") and "409" in src, (
        "assess endpoint no longer guards against re-queueing a running "
        "assessment — a click mid-run double-fires the LLM call."
    )


def test_pending_state_has_an_escape_hatch() -> None:
    """The pending spinner must carry the re-queue button — the state
    was a dead end during the incident."""
    assert "jobs.assessment.requeue" in _VIEW_SRC, (
        "AssessmentView's pending branch lost the re-queue escape hatch."
    )
