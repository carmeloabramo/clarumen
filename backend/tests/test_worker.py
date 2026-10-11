"""Tests for app.worker._execute_claimed's failure handling.

Contract under test: a job deleted while its assessment is in flight
(Sentry PYTHON-FASTAPI-6) surfaces as StaleDataError at the worker's
commit. That is an expected race and must log a warning, not an error —
but only once the row is confirmed gone. Every other failure keeps the
last-resort path: error log + job/queue marked failed.

The real-Postgres reproduction lives in
tests/integration/test_assessment_queue_pg.py; these pin the branching.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch
from uuid import uuid4

from sqlalchemy.orm.exc import StaleDataError

from app import worker
from app.services.assessment_queue import ClaimedItem


def _item() -> ClaimedItem:
    return ClaimedItem(queue_id=uuid4(), job_id=uuid4(), account_id=uuid4(), attempts=1)


def _db(*, commit_raises: Exception, job_exists: bool) -> MagicMock:
    db = MagicMock()
    db.commit.side_effect = [commit_raises, None]
    db.execute.return_value.first.return_value = (1,) if job_exists else None
    return db


def test_job_deleted_mid_run_logs_warning_and_skips_last_resort(caplog) -> None:
    db = _db(commit_raises=StaleDataError("0 were matched"), job_exists=False)

    with (
        patch.object(worker, "run_to_terminal", return_value=(True, None)),
        patch.object(worker.assessment_queue, "finalize") as finalize,
        caplog.at_level("WARNING", logger="app.worker"),
    ):
        worker._execute_claimed(db, _item())

    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert finalize.call_count == 1, "no failed-finalize for a row that is gone"
    assert db.commit.call_count == 1


def test_stale_write_with_job_still_present_stays_an_error(caplog) -> None:
    db = _db(commit_raises=StaleDataError("0 were matched"), job_exists=True)

    with (
        patch.object(worker, "run_to_terminal", return_value=(True, None)),
        patch.object(worker.assessment_queue, "finalize") as finalize,
        caplog.at_level("WARNING", logger="app.worker"),
    ):
        worker._execute_claimed(db, _item())

    assert [r.levelname for r in caplog.records] == ["ERROR"]
    assert finalize.call_args.kwargs["succeeded"] is False
    assert db.commit.call_count == 2


def test_other_exceptions_keep_the_last_resort_path(caplog) -> None:
    db = _db(commit_raises=RuntimeError("connection dropped"), job_exists=True)

    with (
        patch.object(worker, "run_to_terminal", return_value=(True, None)),
        patch.object(worker.assessment_queue, "finalize") as finalize,
        caplog.at_level("WARNING", logger="app.worker"),
    ):
        worker._execute_claimed(db, _item())

    assert [r.levelname for r in caplog.records] == ["ERROR"]
    assert finalize.call_args.kwargs["succeeded"] is False
    assert db.commit.call_count == 2
