"""Real-Postgres integration tests for the assessment queue.

Runs ONLY in the CI `backend-pg` job (marker `pg_integration`,
deselected by default): the claim statement's FOR UPDATE SKIP LOCKED,
the partial indexes, and `make_interval` don't exist on the SQLite
unit-test DB, and the 2026-06-06 CI-hang postmortem taught us not to
ship queue mechanics whose first real execution is production.

Assumes migrations have been applied (`alembic upgrade head` runs as
the previous CI step — which is itself the full-chain migration test).
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import SessionLocal
from app.models.account import Account
from app.models.job import Job
from app.services import assessment_queue as aq

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


@pytest.fixture()
def account(db):
    a = Account(email=f"queue-it-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()  # cascades to jobs + assessment_queue


def _job(db, account) -> Job:
    j = Job(account_id=account.id, raw_text="integration test job " + uuid4().hex)
    db.add(j)
    db.commit()
    return j


def test_enqueue_claim_finalize_roundtrip(db, account) -> None:
    j = _job(db, account)
    aq.enqueue(db, job_id=j.id, account_id=account.id)
    db.commit()

    item = aq.claim(db, worker_id="it-worker")
    assert item is not None and item.job_id == j.id and item.attempts == 1

    # Claim mirrored the job row to running.
    db.expire_all()
    assert db.get(Job, j.id).assessment_status == "running"

    aq.finalize(db, item.queue_id, succeeded=True)
    db.commit()
    state = db.execute(
        text("SELECT state, lease_until FROM assessment_queue WHERE job_id = :j"),
        {"j": str(j.id)},
    ).one()
    assert state.state == "succeeded" and state.lease_until is None


def test_per_account_cap_blocks_third_claim(db, account) -> None:
    for _ in range(3):
        aq.enqueue(db, job_id=_job(db, account).id, account_id=account.id)
    db.commit()

    first = aq.claim(db, "it-w1")
    second = aq.claim(db, "it-w2")
    third = aq.claim(db, "it-w3")
    assert first is not None and second is not None
    assert third is None, "per-account cap of 2 must park the third job"


def test_interactive_priority_outranks_batch(db, account) -> None:
    batch = _job(db, account)
    interactive = _job(db, account)
    aq.enqueue(db, job_id=batch.id, account_id=account.id)  # enqueued FIRST
    aq.enqueue(
        db,
        job_id=interactive.id,
        account_id=account.id,
        priority=aq.PRIORITY_INTERACTIVE,
    )
    db.commit()

    item = aq.claim(db, "it-worker")
    assert item is not None and item.job_id == interactive.id, (
        "a deliberate Refresh click must beat an older batch row"
    )


def test_reaper_requeues_expired_lease_then_fails_at_max_attempts(db, account) -> None:
    j = _job(db, account)
    aq.enqueue(db, job_id=j.id, account_id=account.id)
    db.commit()
    item = aq.claim(db, "it-worker")
    assert item is not None

    # Simulate a dead worker: push the lease into the past.
    db.execute(
        text(
            "UPDATE assessment_queue SET lease_until = now() - interval '1 minute' "
            "WHERE id = :id"
        ),
        {"id": str(item.queue_id)},
    )
    db.commit()

    assert aq.reap_expired(db) == 1
    row = db.execute(
        text("SELECT state, attempts FROM assessment_queue WHERE job_id = :j"),
        {"j": str(j.id)},
    ).one()
    assert row.state == "pending" and row.attempts == 1
    db.expire_all()
    assert db.get(Job, j.id).assessment_status == "pending"

    # Burn the remaining attempts; the reaper must then fail it
    # terminally and mirror the job row.
    for _ in range(2):
        item = aq.claim(db, "it-worker")
        assert item is not None
        db.execute(
            text(
                "UPDATE assessment_queue SET lease_until = now() - interval '1 minute' "
                "WHERE id = :id"
            ),
            {"id": str(item.queue_id)},
        )
        db.commit()
        aq.reap_expired(db)

    row = db.execute(
        text("SELECT state FROM assessment_queue WHERE job_id = :j"), {"j": str(j.id)}
    ).one()
    assert row.state == "failed"
    db.expire_all()
    failed_job = db.get(Job, j.id)
    assert failed_job.assessment_status == "failed"
    assert failed_job.assessment_error


def test_enqueue_revives_terminal_row_with_fresh_attempts(db, account) -> None:
    j = _job(db, account)
    aq.enqueue(db, job_id=j.id, account_id=account.id)
    db.commit()
    item = aq.claim(db, "it-worker")
    aq.finalize(db, item.queue_id, succeeded=False, error="boom")
    db.commit()

    aq.enqueue(db, job_id=j.id, account_id=account.id, priority=aq.PRIORITY_INTERACTIVE)
    db.commit()
    row = db.execute(
        text(
            "SELECT state, attempts, priority, last_error "
            "FROM assessment_queue WHERE job_id = :j"
        ),
        {"j": str(j.id)},
    ).one()
    assert row.state == "pending"
    assert row.attempts == 0, "a user-requested re-run is fresh, not a retry"
    assert row.priority == aq.PRIORITY_INTERACTIVE
    assert row.last_error is None


def test_pending_position_ranks_and_clears(db, account) -> None:
    """pending_position() — the Stage 0.5 expected-wait affordance.

    1-based rank among pending rows, claim-order semantics (priority
    desc, then FIFO); None once the row leaves pending.
    """
    jobs = [_job(db, account) for _ in range(3)]
    # One commit PER enqueue: `now()` is transaction-stable in Postgres,
    # so batching these in one transaction gives all three rows an
    # identical enqueued_at and the strict `<` rank ties them all at
    # position 1 (first CI run of this test failed exactly that way).
    # Production enqueues once per request transaction, so distinct
    # timestamps are the real-world invariant — mirror it here.
    for j in jobs:
        aq.enqueue(db, job_id=j.id, account_id=account.id)
        db.commit()

    assert aq.pending_position(db, jobs[0].id) == 1
    assert aq.pending_position(db, jobs[1].id) == 2
    assert aq.pending_position(db, jobs[2].id) == 3

    # Claiming the head promotes everyone behind it…
    item = aq.claim(db, "it-worker")
    assert item is not None and item.job_id == jobs[0].id
    assert aq.pending_position(db, jobs[1].id) == 1
    # …and the claimed (running) job has no position at all.
    assert aq.pending_position(db, jobs[0].id) is None

    # An interactive enqueue jumps the batch queue — positions track
    # claim order, not arrival order.
    vip = _job(db, account)
    aq.enqueue(db, job_id=vip.id, account_id=account.id, priority=aq.PRIORITY_INTERACTIVE)
    db.commit()
    assert aq.pending_position(db, vip.id) == 1
    assert aq.pending_position(db, jobs[1].id) == 2
    assert aq.pending_position(db, jobs[2].id) == 3


def test_job_deleted_mid_assessment_is_not_a_worker_error(db, account, monkeypatch, caplog) -> None:
    """Sentry PYTHON-FASTAPI-6: a job deleted while its assessment is
    in flight (the LLM call leaves a 60-110s window) made the worker's
    commit raise StaleDataError and log at error level. It is an
    expected race — the worker must discard the result quietly."""
    from app import worker

    j = _job(db, account)
    job_id = j.id
    aq.enqueue(db, job_id=job_id, account_id=account.id)
    db.commit()
    item = aq.claim(db, "it-worker")
    assert item is not None

    def _run_while_user_deletes(session, account_id, jid):
        job = session.get(Job, jid)
        # The user's DELETE /jobs/{id} lands on another connection while
        # the "LLM call" is in flight.
        other = SessionLocal()
        try:
            other.execute(text("DELETE FROM jobs WHERE id = :id"), {"id": str(jid)})
            other.commit()
        finally:
            other.close()
        job.assessment_status = "succeeded"
        return True, None

    monkeypatch.setattr(worker, "run_to_terminal", _run_while_user_deletes)

    with caplog.at_level("WARNING", logger="app.worker"):
        worker._execute_claimed(db, item)

    assert not [r for r in caplog.records if r.levelname == "ERROR"], (
        "a job deleted mid-run is not a worker fault — no error-level log"
    )
    assert any("deleted" in r.getMessage() for r in caplog.records)
    gone = db.execute(
        text(
            "SELECT (SELECT count(*) FROM jobs WHERE id = :j)"
            " + (SELECT count(*) FROM assessment_queue WHERE job_id = :j)"
        ),
        {"j": str(job_id)},
    ).scalar_one()
    assert gone == 0
