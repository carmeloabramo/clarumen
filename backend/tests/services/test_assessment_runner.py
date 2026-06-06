"""Tests for app.services.assessment_runner.

Two contracts under test:

1. CONCURRENCY_CAP_PER_ACCOUNT is 2 (pinned — the docstring + the
   plan + the operator runbook all reference this value, so a silent
   change should fail a test, not just a code review).

2. `fire_assessment` short-circuits when the account already has the
   cap running. The LLM call (`assessor.assess_job`) MUST NOT fire
   when count >= cap, and the row MUST stay in 'pending' state so a
   running chain's drain loop picks it up on completion (chain-drain,
   2026-06-06 incident fix).

The DB is mocked the same way `test_analytics.py` mocks SessionLocal:
patch the module-level binding and inject a MagicMock session whose
chained query results we control.

MagicMock + chain-drain trap (caused a CI hang, 2026-06-06): the drain
loop exits when `_next_pending_id` → `db.execute(...).scalar_one_or_none()`
returns None — but on a bare MagicMock that returns another (truthy)
MagicMock, so the loop never exits. Every test that lets
`fire_assessment` reach a non-`parked` outcome MUST stub
`session.execute.return_value.scalar_one_or_none.return_value = None`.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.services.assessment_runner import (
    CONCURRENCY_CAP_PER_ACCOUNT,
    fire_assessment,
)


def test_concurrency_cap_constant_is_two() -> None:
    """Pinned: the runbook + plan reference this. Bumping it should
    require an explicit code review (test failure forces the conversation)."""
    assert CONCURRENCY_CAP_PER_ACCOUNT == 2


def test_fire_assessment_skips_when_cap_reached() -> None:
    """When `count(running) >= cap`, the function must return without
    calling the LLM and without transitioning the row to running. The
    row stays at 'pending' so a future trigger (manual refresh or
    scheduled sweep) can pick it up."""
    account_id = uuid4()
    job_id = uuid4()

    # Mock job row — owned by the account, in pending state.
    job = MagicMock()
    job.account_id = account_id
    job.assessment_status = "pending"

    session = MagicMock()
    session.get.return_value = job

    # The count query: return cap (2). Anything >= cap should trigger
    # the short-circuit.
    count_result = MagicMock()
    count_result.scalar_one.return_value = CONCURRENCY_CAP_PER_ACCOUNT
    session.execute.return_value = count_result

    with patch("app.services.assessment_runner.SessionLocal", return_value=session):
        with patch("app.services.assessment_runner.assessor") as mock_assessor:
            fire_assessment(account_id, job_id)
            # LLM call must not fire when the cap is reached.
            mock_assessor.assess_job.assert_not_called()

    # The function must not have committed any state change for this row
    # (commit() may have been called as part of the count query rollback
    # protection, but no update flipping status to 'running' should have
    # been executed).
    # We verify by checking that the only execute call was the count
    # query — no second execute for the UPDATE.
    assert session.execute.call_count == 1, (
        "fire_assessment should short-circuit after the count query when "
        "the concurrency cap is reached, not issue an UPDATE"
    )


def test_fire_assessment_skips_when_job_not_found() -> None:
    """If the job row doesn't exist (deleted between schedule and run)
    or belongs to a different account, fire_assessment must return
    cleanly without raising."""
    account_id = uuid4()
    job_id = uuid4()

    session = MagicMock()
    session.get.return_value = None  # job not found
    # 'skipped' outcome → the chain-drain loop queries for more parked
    # work; report none or the loop spins on truthy MagicMocks forever.
    session.execute.return_value.scalar_one_or_none.return_value = None

    with patch("app.services.assessment_runner.SessionLocal", return_value=session):
        with patch("app.services.assessment_runner.assessor") as mock_assessor:
            # Must not raise.
            fire_assessment(account_id, job_id)
            mock_assessor.assess_job.assert_not_called()


def test_fire_assessment_skips_when_owner_mismatch() -> None:
    """Owner mismatch is treated the same as not-found (avoid leaking
    the existence of a job to a different account's scheduler call)."""
    account_id = uuid4()
    other_account_id = uuid4()
    job_id = uuid4()

    job = MagicMock()
    job.account_id = other_account_id  # different from requesting account
    job.assessment_status = "pending"

    session = MagicMock()
    session.get.return_value = job
    # Same chain-drain stub as the not-found test — see module docstring.
    session.execute.return_value.scalar_one_or_none.return_value = None

    with patch("app.services.assessment_runner.SessionLocal", return_value=session):
        with patch("app.services.assessment_runner.assessor") as mock_assessor:
            fire_assessment(account_id, job_id)
            mock_assessor.assess_job.assert_not_called()
