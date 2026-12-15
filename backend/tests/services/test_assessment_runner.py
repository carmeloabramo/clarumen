"""Tests for app.services.assessment_runner.run_to_terminal.

Contracts under test (Stage 0 queue design, 2026-06-06):

1. Skip paths (job missing / owner mismatch) return (False, error)
   WITHOUT calling the LLM.
2. The budget gate fires inside the worker path: when budget check
   raises, the LLM must not be called and the job is staged `failed`
   with the budget error.
3. The transaction contract: run_to_terminal STAGES writes and never
   commits — the worker commits job + queue terminal state in one
   transaction (the property that prevents duplicate Opus calls when
   a worker dies between "job succeeded" and "queue done").

The DB session is a MagicMock injected directly — run_to_terminal
takes the session as an argument (no SessionLocal patching needed,
unlike the old fire_assessment runner).
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.services.assessment_runner import run_to_terminal


def test_returns_failed_when_job_not_found() -> None:
    """Job deleted between enqueue and claim: (False, error), no LLM."""
    db = MagicMock()
    db.get.return_value = None

    with patch("app.services.assessment_runner.assessor") as mock_assessor:
        ok, err = run_to_terminal(db, uuid4(), uuid4())

    assert ok is False and err
    mock_assessor.assess_job.assert_not_called()


def test_returns_failed_on_owner_mismatch() -> None:
    """Owner mismatch is treated the same as not-found (avoid leaking
    the existence of a job to a different account's queue row)."""
    account_id = uuid4()
    job = MagicMock()
    job.account_id = uuid4()  # different from requesting account

    db = MagicMock()
    db.get.return_value = job

    with patch("app.services.assessment_runner.assessor") as mock_assessor:
        ok, err = run_to_terminal(db, account_id, uuid4())

    assert ok is False and err
    mock_assessor.assess_job.assert_not_called()


def test_budget_gate_blocks_llm_call_and_stages_failed() -> None:
    """Budget exhausted: LLM must not fire; job staged failed with the
    budget error; the error is also returned for the queue row."""
    account_id = uuid4()
    job = MagicMock()
    job.account_id = account_id

    db = MagicMock()
    db.get.return_value = job

    with (
        patch("app.services.assessment_runner.budget_service") as mock_budget,
        patch("app.services.assessment_runner.assessor") as mock_assessor,
        patch("app.services.assessment_runner.track"),
    ):
        mock_budget.check.side_effect = RuntimeError("budget exceeded")
        ok, err = run_to_terminal(db, account_id, job_id=uuid4())

    assert ok is False
    assert err and "budget" in err.lower()
    assert job.assessment_status == "failed"
    assert job.assessment_error == err
    mock_assessor.assess_job.assert_not_called()


def test_never_commits_the_session() -> None:
    """The transaction contract: staging only. The worker owns the
    single commit that lands job result + queue terminal state
    atomically. A commit here would re-open the duplicate-Opus-call
    window on worker death."""
    account_id = uuid4()
    job = MagicMock()
    job.account_id = account_id

    db = MagicMock()
    db.get.return_value = job

    with (
        patch("app.services.assessment_runner.budget_service") as mock_budget,
        patch("app.services.assessment_runner.assessor"),
        patch("app.services.assessment_runner.track"),
    ):
        # Budget-failure path: stages `failed` — still must not commit.
        mock_budget.check.side_effect = RuntimeError("budget exceeded")
        run_to_terminal(db, account_id, uuid4())

    db.commit.assert_not_called()


def test_schema_error_after_retry_stages_schema_message() -> None:
    """When both assessor attempts parse but miss the schema, the job shows
    the "malformed" error (not "service unavailable") and the schema_invalid
    reason is tracked."""
    from app.agents.assessor import AssessmentSchemaError

    account_id = uuid4()
    job = MagicMock()
    job.account_id = account_id
    db = MagicMock()
    db.get.return_value = job

    with (
        patch("app.services.assessment_runner.budget_service"),
        patch("app.services.assessment_runner.assessor") as mock_assessor,
        patch("app.services.assessment_runner.track") as mock_track,
    ):
        mock_assessor.assess_job.side_effect = AssessmentSchemaError("bad")
        ok, err = run_to_terminal(db, account_id, uuid4())

    assert ok is False
    assert err and "malformed" in err
    assert job.assessment_status == "failed"
    assert any(
        c.kwargs.get("properties", {}).get("reason") == "schema_invalid"
        for c in mock_track.call_args_list
    )
