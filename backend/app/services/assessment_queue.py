"""Assessment work queue — enqueue, atomic claim, finalize, reaper.

Stage 0 of the throughput design (decisions log 2026-06-06). Replaces
the FastAPI BackgroundTasks + chain-drain mechanism: the API only
INSERTs queue rows; dedicated worker processes (app/worker.py) claim
and execute them.

Concurrency model
-----------------
Two caps, both enforced *inside* the claim statement so the count,
the cap check, and the claim are atomic under row locks — no
read-then-write race (the defect the old COUNT-then-UPDATE cap had):

- ACCOUNT_CAP (2): one account can't monopolise workers.
- settings.assessment_global_concurrency: keeps aggregate in-flight
  Opus calls under the org rate limit regardless of account count.

Fairness: candidates are ordered by their account's current running
count (an idle account beats a bursting one), then priority
(interactive Refresh beats burst paste), then age.

FOR UPDATE SKIP LOCKED means concurrent workers never block on or
double-claim a row. Deliberately poll-based — LISTEN/NOTIFY breaks on
Supabase's transaction-mode pooler (the cloud migration target), and
the idle claim probe is index-only via ix_aq_claimable.

Recovery: a claim takes a `lease_until` visibility timeout. Workers
that die leave an expired lease; `reap_expired` re-queues it, or
fails it once attempts reach max_attempts. This replaces the
startup-only orphan sweep.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.models.assessment_queue import AssessmentQueue

log = logging.getLogger(__name__)

# Per-account in-flight cap. Pinned by tests — bumping it should force
# a conversation, not slip through review.
ACCOUNT_CAP = 2

# Priorities for the claim ORDER BY.
PRIORITY_BATCH = 0  # auto-fire on job creation
PRIORITY_INTERACTIVE = 1  # deliberate Refresh click


@dataclass(frozen=True)
class ClaimedItem:
    queue_id: UUID
    job_id: UUID
    account_id: UUID
    attempts: int


def enqueue(db: Session, *, job_id: UUID, account_id: UUID, priority: int = PRIORITY_BATCH) -> None:
    """Insert (or revive) the queue row for a job. Caller commits.

    Upsert semantics on the UNIQUE(job_id) row:
    - no row → fresh pending row
    - terminal row (succeeded/failed) → revived: back to pending with
      attempts reset (a user-requested re-run is a fresh job, not a
      retry of the old failure)
    - pending row → priority raised if the new request outranks it
    - running row → left untouched (the API 409-guards this path; if a
      race slips through, the in-flight run simply completes)
    """
    db.execute(
        text(
            """
            INSERT INTO assessment_queue (job_id, account_id, priority)
            VALUES (:job_id, :account_id, :priority)
            ON CONFLICT (job_id) DO UPDATE SET
                state = CASE WHEN assessment_queue.state = 'running'
                             THEN assessment_queue.state ELSE 'pending' END,
                priority = GREATEST(assessment_queue.priority, EXCLUDED.priority),
                attempts = CASE WHEN assessment_queue.state IN ('succeeded', 'failed')
                                THEN 0 ELSE assessment_queue.attempts END,
                last_error = CASE WHEN assessment_queue.state = 'running'
                                  THEN assessment_queue.last_error ELSE NULL END,
                lease_until = CASE WHEN assessment_queue.state = 'running'
                                   THEN assessment_queue.lease_until ELSE NULL END,
                locked_by = CASE WHEN assessment_queue.state = 'running'
                                 THEN assessment_queue.locked_by ELSE NULL END,
                enqueued_at = CASE WHEN assessment_queue.state = 'running'
                                   THEN assessment_queue.enqueued_at ELSE now() END,
                updated_at = now()
            """
        ),
        {"job_id": str(job_id), "account_id": str(account_id), "priority": priority},
    )


# The atomic claim. The running/global CTEs, the cap checks, and the
# pending→running flip happen in ONE statement under row locks.
# ORDER BY: least-loaded account first (fairness), then priority
# (interactive beats batch), then FIFO.
_CLAIM_SQL = text(
    """
    WITH running AS (
        SELECT account_id, count(*) AS n
        FROM assessment_queue
        WHERE state = 'running' AND lease_until > now()
        GROUP BY account_id
    ),
    global_running AS (
        SELECT count(*) AS n
        FROM assessment_queue
        WHERE state = 'running' AND lease_until > now()
    ),
    candidate AS (
        SELECT q.id
        FROM assessment_queue q
        LEFT JOIN running r ON r.account_id = q.account_id
        WHERE q.state = 'pending'
          AND COALESCE(r.n, 0) < :account_cap
          AND (SELECT n FROM global_running) < :global_cap
        ORDER BY COALESCE(r.n, 0) ASC, q.priority DESC, q.enqueued_at ASC
        FOR UPDATE OF q SKIP LOCKED
        LIMIT 1
    )
    UPDATE assessment_queue q
    SET state = 'running',
        attempts = q.attempts + 1,
        started_at = now(),
        lease_until = now() + make_interval(secs => :lease_seconds),
        locked_by = :worker_id,
        updated_at = now()
    FROM candidate c
    WHERE q.id = c.id
    RETURNING q.id, q.job_id, q.account_id, q.attempts
    """
)


def claim(db: Session, worker_id: str) -> ClaimedItem | None:
    """Atomically claim the next assessment, or None if nothing is
    claimable (empty backlog or caps reached). Commits.

    Mirrors `jobs.assessment_status = 'running'` in the same
    transaction so the UI poll sees the transition exactly when the
    lease starts.
    """
    row = db.execute(
        _CLAIM_SQL,
        {
            "account_cap": ACCOUNT_CAP,
            "global_cap": settings.assessment_global_concurrency,
            "lease_seconds": settings.assessment_lease_seconds,
            "worker_id": worker_id,
        },
    ).first()
    if row is None:
        db.rollback()  # release the (empty) transaction promptly
        return None

    item = ClaimedItem(
        queue_id=row.id, job_id=row.job_id, account_id=row.account_id, attempts=row.attempts
    )
    db.execute(
        text(
            """
            UPDATE jobs
            SET assessment_status = 'running',
                assessment_started_at = now(),
                assessment_error = NULL
            WHERE id = :job_id
            """
        ),
        {"job_id": str(item.job_id)},
    )
    db.commit()
    return item


def finalize(db: Session, queue_id: UUID, *, succeeded: bool, error: str | None = None) -> None:
    """Stage the terminal queue-state write. Does NOT commit — the
    caller commits this together with the job-row result writes so a
    worker death can't leave a succeeded job with a live lease (which
    the reaper would re-run, burning a duplicate Opus call)."""
    q = db.get(AssessmentQueue, queue_id)
    if q is None:  # row deleted under us (job/account deletion cascade)
        return
    q.state = "succeeded" if succeeded else "failed"
    q.lease_until = None
    q.locked_by = None
    q.last_error = error


_REAP_SQL = text(
    """
    UPDATE assessment_queue
    SET state = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'pending' END,
        last_error = CASE WHEN attempts >= max_attempts
                          THEN 'lease expired; max attempts exhausted'
                          ELSE last_error END,
        lease_until = NULL,
        locked_by = NULL,
        updated_at = now()
    WHERE state = 'running' AND lease_until < now()
    RETURNING job_id, state
    """
)


def reap_expired(db: Session) -> int:
    """Re-queue (or terminally fail) rows whose lease expired — the
    worker that claimed them died mid-run. Mirrors `jobs` for both
    outcomes so the UI never shows a phantom in-flight run. Commits.
    Any worker may run this; it's idempotent."""
    rows = db.execute(_REAP_SQL).all()
    if not rows:
        db.rollback()
        return 0
    requeued = 0
    failed = 0
    for job_id, new_state in rows:
        if new_state == "pending":
            requeued += 1
            db.execute(
                text(
                    """
                    UPDATE jobs
                    SET assessment_status = 'pending', assessment_started_at = NULL
                    WHERE id = :job_id
                    """
                ),
                {"job_id": str(job_id)},
            )
        else:
            failed += 1
            db.execute(
                text(
                    """
                    UPDATE jobs
                    SET assessment_status = 'failed',
                        assessment_error = 'Assessment was interrupted repeatedly. '
                                           || 'Click Retry to try again.'
                    WHERE id = :job_id
                    """
                ),
                {"job_id": str(job_id)},
            )
    db.commit()
    # Re-queues are expected operational noise (a worker restart); only
    # a row exhausting max_attempts warrants attention.
    if requeued:
        log.info("assessment_queue: reaper re-queued %d expired lease(s)", requeued)
    if failed:
        log.warning("assessment_queue: reaper terminally failed %d row(s)", failed)
    return len(rows)


def pending_position(db: Session, job_id: UUID) -> int | None:
    """1-based queue position of a pending job among all claimable
    rows (None if the job has no pending queue row). Cheap enough for
    the UI poll; used by the expected-wait affordance.

    Known approximation: this ranks by priority desc → FIFO only.
    _CLAIM_SQL adds a third tier (least-loaded account first), so a
    position-2 job can be claimed before position 1 when account caps
    bite. Do NOT "fix" this by mirroring the fairness tier — it would
    need the running-count join on every poll tick for a number that
    never promised "you're next"."""
    # Correlated count anchored on `mine`: when the job has no pending
    # queue row the outer SELECT yields no row at all → None. (A plain
    # `count(*) + 1` over a join would return 1 for a missing row.)
    return db.execute(
        text(
            """
            SELECT (
                SELECT count(*)
                FROM assessment_queue older
                WHERE older.state = 'pending'
                  AND (older.priority > mine.priority
                       OR (older.priority = mine.priority
                           AND older.enqueued_at < mine.enqueued_at))
            ) + 1
            FROM assessment_queue mine
            WHERE mine.job_id = :job_id AND mine.state = 'pending'
            """
        ),
        {"job_id": str(job_id)},
    ).scalar_one_or_none()


__all__ = [
    "ACCOUNT_CAP",
    "PRIORITY_BATCH",
    "PRIORITY_INTERACTIVE",
    "ClaimedItem",
    "claim",
    "enqueue",
    "finalize",
    "pending_position",
    "reap_expired",
]
