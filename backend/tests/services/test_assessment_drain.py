"""Guards on the assessment queue wiring (Stage 0 throughput design,
2026-06-06; supersedes the chain-drain pins from the same day's
stuck-assessment incident — the queue table + worker now own what the
chain-drain loop did).

House AST/structure pattern: pin the wiring whose absence made the
original incident possible (parked pending rows with nothing to
re-fire them), plus the new load-bearing properties of the queue.
"""
from __future__ import annotations

import ast
from pathlib import Path

from app.services.assessment_queue import _CLAIM_SQL, ACCOUNT_CAP

_BACKEND = Path(__file__).resolve().parents[2]
_QUEUE_SRC = (_BACKEND / "app" / "services" / "assessment_queue.py").read_text(
    encoding="utf-8"
)
_WORKER_SRC = (_BACKEND / "app" / "worker.py").read_text(encoding="utf-8")
_JOBS_SRC = (_BACKEND / "app" / "api" / "jobs.py").read_text(encoding="utf-8")
_VIEW_SRC = (
    _BACKEND.parent / "frontend" / "src" / "components" / "AssessmentView.tsx"
).read_text(encoding="utf-8")


def _fn(src: str, name: str) -> ast.FunctionDef:
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def test_account_cap_is_two() -> None:
    """Pinned: the runbook + plan reference this. Bumping it should
    require an explicit code review (test failure forces the
    conversation)."""
    assert ACCOUNT_CAP == 2


def test_claim_is_atomic_and_capped() -> None:
    """The claim must enforce both caps INSIDE the locking statement.
    A separate count-then-update re-opens the cap race the old runner
    had, and losing SKIP LOCKED lets two workers grab the same row."""
    sql = str(_CLAIM_SQL)
    assert "SKIP LOCKED" in sql, "claim lost FOR UPDATE SKIP LOCKED"
    assert ":account_cap" in sql and ":global_cap" in sql, (
        "claim no longer enforces per-account + global caps atomically"
    )
    assert "ORDER BY" in sql and "priority" in sql, (
        "claim lost its fairness/priority ordering"
    )


def test_api_enqueues_in_the_job_transaction() -> None:
    """Both producer endpoints must enqueue via assessment_queue —
    inside the same transaction as the job write. Re-introducing
    BackgroundTasks here re-creates the 'job exists but never queued'
    window AND the lost-work-on-restart defect."""
    for endpoint in ("create_job", "assess"):
        src = ast.unparse(_fn(_JOBS_SRC, endpoint))
        assert "assessment_queue.enqueue" in src, (
            f"{endpoint} no longer enqueues the assessment — rows will "
            "park at pending forever (2026-06-06 incident)."
        )
        assert "background_tasks" not in src, (
            f"{endpoint} regressed to in-process BackgroundTasks."
        )


def test_assess_endpoint_rejects_running() -> None:
    """POST /jobs/{id}/assess must 409 on a live run — an unconditional
    pending reset would double-fire the Opus call."""
    src = ast.unparse(_fn(_JOBS_SRC, "assess"))
    assert '== \'running\'' in src.replace('"', "'") and "409" in src, (
        "assess endpoint no longer guards against re-queueing a running "
        "assessment — a click mid-run double-fires the LLM call."
    )


def test_worker_commits_job_and_queue_terminal_state_together() -> None:
    """`finalize` must be staged BEFORE the worker's commit so job
    result + queue terminal state land in one transaction. Splitting
    them re-opens the duplicate-Opus-call window on worker death."""
    src = ast.unparse(_fn(_WORKER_SRC, "_execute_claimed"))
    finalize_pos = src.find("assessment_queue.finalize")
    commit_pos = src.find("db.commit")
    assert finalize_pos != -1, "_execute_claimed no longer finalizes the queue row"
    assert commit_pos != -1 and finalize_pos < commit_pos, (
        "_execute_claimed must finalize the queue row before committing "
        "(single-transaction terminal write)"
    )


def test_worker_runs_the_reaper() -> None:
    """Continuous lease recovery replaced the startup-only orphan
    sweep. Without the reaper, a killed worker strands rows at
    `running` until... nothing — forever."""
    src = ast.unparse(_fn(_WORKER_SRC, "_reaper_loop"))
    assert "reap_expired" in src, "worker lost its reaper loop"


def test_pending_state_has_an_escape_hatch() -> None:
    """The pending spinner must carry the re-queue button — the state
    was a dead end during the original incident."""
    assert "jobs.assessment.requeue" in _VIEW_SRC, (
        "AssessmentView's pending branch lost the re-queue escape hatch."
    )


def test_job_detail_surfaces_queue_position() -> None:
    """Stage 0.5: the poll endpoint must wire pending_position() into
    the response, and the pending UI must render it. Either side
    silently dropping the field degrades pending back to an opaque
    spinner (no expected-wait signal)."""
    src = ast.unparse(_fn(_JOBS_SRC, "get_job"))
    assert "pending_position" in src, (
        "get_job no longer computes the queue position for pending jobs."
    )
    assert "jobs.assessment.queuePosition" in _VIEW_SRC, (
        "AssessmentView's pending branch lost the queue-position line."
    )
