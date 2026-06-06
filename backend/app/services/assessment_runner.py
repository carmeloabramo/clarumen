"""Background-task runner for auto-fired job assessments.

Auto-fire model: POST /jobs queues `fire_assessment` as a FastAPI
BackgroundTask. The HTTP response returns within typical latency
(<500ms); the Opus 4.7 call (~60-110s with thinking_effort=medium)
happens after the response is sent. The user sees the job land in
their list immediately and polls the assessment slot for state
transitions.

The pattern is intentionally minimal — no generic `agent_jobs` table,
no celery, no redis. The row sentinel (`jobs.assessment_status`) IS
the in-flight state store. Single-machine assumption holds at current
scale; revisit if/when we scale horizontally.

Three load-bearing details:

1. **Concurrency cap** of 2 running assessments per account. If a user
   pastes 20 jobs at once, only 2 fire at a time; the rest land at
   `pending`. **Chain-drain (2026-06-06)**: when a running assessment
   reaches a terminal state, its worker loop immediately picks up the
   account's oldest parked `pending` row and processes it — a burst
   drains unattended in up-to-2 parallel chains. (Production incident
   2026-06-06: 5 of 15 added jobs parked at `pending` forever because
   nothing re-fired them — the prior "implicit manual-refresh sweep"
   did not exist in the UI either.)

2. **Orphan sweep on app startup** (in `main.py`). A process killed
   mid-assessment leaves the row at `running`; the sweep resets any
   `running` row older than 5 minutes back to `pending` on startup.
   5 min >> the longest legitimate run (~2 min p95).

3. **Budget gate inside the task**, not just at the HTTP layer. A user
   who has already burned the daily Opus budget should not see new
   jobs auto-fire — they should land at `failed` with a clear error
   the user can dismiss / retry tomorrow.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, text, update

from app.agents import LLMError, assessor
from app.db import SessionLocal
from app.models.job import Job, JobEvent
from app.schemas.assessment import Assessment, ValidationError, render_markdown
from app.services import budget as budget_service
from app.services.analytics import track

log = logging.getLogger(__name__)

# How many assessments per account can be `running` at once. Higher
# values mean a single user can monopolise a worker; lower values mean
# legitimate bursts queue longer. 2 is a compromise: drains a 20-job
# paste in ~10×2-minute waves without making the worker single-tenant.
CONCURRENCY_CAP_PER_ACCOUNT = 2

# Defensive ceiling on how many rows one chain-drain loop may process.
# In production the loop is naturally bounded by the account's pending
# count, but every iteration can fire an Opus call — a pathological
# state must degrade to "stop draining and log loudly", never "spin
# and burn budget". 50 ≫ any realistic paste burst.
_MAX_DRAIN_PER_CHAIN = 50

# User-facing error strings. Kept short — they render inline in the
# JobDetail assessment slot, so length is a UX cost.
_ERROR_BUDGET = "Daily LLM budget reached. Try again tomorrow or contact support."
_ERROR_LLM = "Assessment service temporarily unavailable. Click Retry to try again."
_ERROR_SCHEMA = "Assessment came back malformed. Click Retry to try again."
_ERROR_UNKNOWN = "Unexpected error during assessment. Click Retry to try again."


def fire_assessment(account_id: UUID, job_id: UUID) -> None:
    """Run an assessment in the background, then drain parked work.

    Called from FastAPI's BackgroundTasks. Opens its own DB session
    (the request session is already closed by the time this runs).
    Never raises — every failure mode lands cleanly in the row state.

    Chain-drain: after the requested job reaches a terminal state, the
    loop picks up the account's oldest parked `pending` row and keeps
    going until none remain or the concurrency cap blocks (in which
    case the other running chain owns the drain). The race-safe
    pending→running UPDATE inside `_process_one` prevents two chains
    from grabbing the same row.
    """
    db = SessionLocal()
    try:
        drained = 0
        next_id: UUID | None = job_id
        while next_id is not None:
            if drained >= _MAX_DRAIN_PER_CHAIN:
                log.warning(
                    "fire_assessment: drain bound (%d) reached for account %s; "
                    "remaining pending rows wait for the next trigger",
                    _MAX_DRAIN_PER_CHAIN,
                    account_id,
                )
                return
            drained += 1
            outcome = _process_one(db, account_id, next_id)
            if outcome == "parked":
                # Cap reached — our row stays pending and a running
                # chain will drain it when its current job finishes.
                return
            # 'terminal' freed this chain's slot; 'skipped' means the
            # row was taken by another chain or no longer exists —
            # either way, look for more parked work.
            next_id = _next_pending_id(db, account_id)
    finally:
        db.close()


def _next_pending_id(db, account_id: UUID) -> UUID | None:
    """Oldest parked `pending` row for the account, if any."""
    return db.execute(
        select(Job.id)
        .where(
            Job.account_id == account_id,
            Job.assessment_status == "pending",
        )
        .order_by(Job.created_at.asc())
        .limit(1)
    ).scalar_one_or_none()


def _process_one(db, account_id: UUID, job_id: UUID) -> str:
    """Run a single assessment to a terminal state.

    Returns one of:
      'terminal' — the row reached succeeded/failed (slot freed; the
                   caller's chain should look for more parked work)
      'parked'   — concurrency cap reached; row left at pending
      'skipped'  — row missing, foreign, or no longer pending (raced
                   with another chain); caller may continue draining
    """
    try:
        job = db.get(Job, job_id)
        if job is None or job.account_id != account_id:
            log.warning(
                "fire_assessment: job %s not found or owner mismatch", job_id
            )
            return "skipped"

        # Concurrency gate. Leave the row at `pending`; one of the
        # running chains drains it on completion (chain-drain above).
        running_count = db.execute(
            select(func.count())
            .select_from(Job)
            .where(
                Job.account_id == account_id,
                Job.assessment_status == "running",
            )
        ).scalar_one()
        if running_count >= CONCURRENCY_CAP_PER_ACCOUNT:
            log.info(
                "fire_assessment: concurrency cap reached for account %s "
                "(%d running); job %s stays pending",
                account_id,
                running_count,
                job_id,
            )
            return "parked"

        # Race-safe transition: only flip if still pending. Avoids
        # double-firing when a manual refresh clicks during the window
        # between scheduling and execution.
        # `func.now()` is safe here even though it returns
        # transaction_start_time (the gotcha that broke `assessment_at`).
        # This UPDATE runs in a freshly-committed session: the prior
        # `db.commit()` above ended any transaction, so this statement
        # opens a new one whose start_time ~= wall clock at execution.
        # Contrast with the success-path `assessment_at` write, which
        # runs inside a long-lived transaction opened at db.refresh
        # *before* the LLM call — there NOW() would skew by 60-110s
        # and we use Python datetime.now() instead.
        updated = db.execute(
            update(Job)
            .where(Job.id == job_id, Job.assessment_status == "pending")
            .values(
                assessment_status="running",
                assessment_started_at=func.now(),
                assessment_error=None,
            )
        ).rowcount
        db.commit()
        if updated == 0:
            log.info(
                "fire_assessment: job %s not in pending state; skipping",
                job_id,
            )
            return "skipped"

        # Re-fetch with the new state so subsequent writes round-trip
        # consistently.
        db.refresh(job)

        # Budget gate inside the task, not just at the HTTP layer.
        try:
            budget_service.check(db, account_id)
        except Exception:
            _mark_failed(db, job, _ERROR_BUDGET)
            track(
                "job_assessment_auto_failed",
                account_id=account_id,
                properties={"reason": "budget_exceeded"},
            )
            return "terminal"

        track("job_assessment_auto_fired", account_id=account_id)

        # The actual LLM call.
        try:
            raw = assessor.assess_job(db, account_id, job.raw_text)
        except LLMError as e:
            log.warning("LLM call failed for job %s: %s", job_id, e)
            _mark_failed(db, job, _ERROR_LLM)
            track(
                "job_assessment_auto_failed",
                account_id=account_id,
                properties={"reason": "llm_error"},
            )
            return "terminal"
        except Exception as e:
            log.exception("Unexpected error during assessment for job %s", job_id)
            _mark_failed(db, job, _ERROR_UNKNOWN)
            track(
                "job_assessment_auto_failed",
                account_id=account_id,
                properties={"reason": "unknown", "error_type": type(e).__name__},
            )
            return "terminal"

        # Parse + render. Mirrors the synchronous path in api/jobs.py
        # so the persisted shape is identical.
        try:
            parsed = Assessment.model_validate(raw)
        except ValidationError as e:
            log.warning("Assessment schema invalid for job %s: %s", job_id, e)
            _mark_failed(db, job, _ERROR_SCHEMA)
            track(
                "job_assessment_auto_failed",
                account_id=account_id,
                properties={"reason": "schema_invalid"},
            )
            return "terminal"

        job.assessment_json = parsed.model_dump()
        job.assessment_md = render_markdown(parsed)
        job.fit_score = parsed.overall.fit_score
        job.tier = parsed.overall.tier
        job.cv_variant_used = parsed.overall.recommended_cv_slot
        job.assessment_status = "succeeded"
        # Python wall-clock — NOT func.now() / SELECT NOW(). Postgres
        # `now()` returns transaction_start_time, and this session's
        # current transaction was opened at the `db.refresh(job)` call
        # *before* the long-running LLM call. Using NOW() here recorded
        # a time ~3-8ms after assessment_started_at, not the actual
        # completion time. See decisions log 2026-05-17 "0061 saga".
        job.assessment_at = datetime.now(UTC)
        job.assessment_error = None
        db.add(
            JobEvent(
                job_id=job.id,
                event_type="assessed",
                payload_json={
                    "fit_score": job.fit_score,
                    "tier": job.tier,
                    "auto_fired": True,
                },
            )
        )
        db.commit()

        track(
            "job_assessment_auto_succeeded",
            account_id=account_id,
            properties={"fit_score": job.fit_score, "tier": job.tier},
        )
        return "terminal"
    except Exception:
        # Last-resort guard: if anything escapes the per-branch handling,
        # don't crash the worker. Attempt to mark the row failed so the
        # user sees a Retry button next time. Counts as terminal so the
        # chain keeps draining — one bad job must not strand the queue.
        log.exception("fire_assessment: unexpected outer exception, job=%s", job_id)
        try:
            db.rollback()
            job = db.get(Job, job_id)
            if job is not None and job.assessment_status == "running":
                _mark_failed(db, job, _ERROR_UNKNOWN)
        except Exception:
            log.exception("fire_assessment: also failed to mark row failed")
        return "terminal"


def _mark_failed(db, job: Job, error_message: str) -> None:
    """Transition a row to `failed` with a user-facing error.

    Caller is responsible for log/track; this helper only writes state.
    """
    job.assessment_status = "failed"
    job.assessment_error = error_message
    db.commit()


def sweep_orphans() -> int:
    """Re-queue or recover assessments that got stuck.

    Two failure modes are recovered here, both called from the FastAPI
    lifespan startup hook in main.py:

    1. **Stuck `running`** — a row whose BackgroundTask was killed
       mid-LLM-call (worker process death). The row never transitioned
       past `running`. Reset to `pending` so any subsequent manual
       refresh re-fires the task. 5-minute threshold >> p95 of ~2 min.

    2. **Stuck `pending`** — the `/jobs/{id}/assess` endpoint commits
       `status='pending'` *before* queueing the BackgroundTask. If the
       api container restarts in that narrow window (BackgroundTasks
       are in-process; not durable across restarts), the row stays at
       `pending` with NULL `assessment_started_at` forever. Reset to
       `idle` so the UI surfaces the manual Run button — don't
       auto-re-queue here, because the original task may have died for
       a reason and we don't want a hot-restart loop to fan out N
       parallel Opus calls. 2-minute threshold >> any legitimate
       BackgroundTask startup latency (sub-second).

    Returns the total number of rows recovered across both branches.
    """
    db = SessionLocal()
    try:
        # Raw SQL: PG `interval` literals are awkward to express
        # through SQLAlchemy's typed expression layer. The predicates
        # are static and the SQL is unambiguous.
        #
        # ORDER MATTERS. Within a single transaction, PG statement-level
        # visibility means the second UPDATE sees rows the first just
        # modified. Run pending→idle FIRST (predicate only matches
        # pre-existing stuck-pending rows; doesn't match anything we'd
        # modify in the running→pending step that follows). Then run
        # running→pending (its writes produce `pending` rows with NULL
        # started_at — which WOULD satisfy the pending→idle predicate
        # if we ran them in the other order, causing stuck-running
        # rows to be wrongly demoted past `pending` to `idle` in one
        # sweep).
        pending_result = db.execute(
            text(
                "UPDATE jobs SET assessment_status = 'idle' "
                "WHERE assessment_status = 'pending' "
                "AND assessment_started_at IS NULL "
                "AND created_at < (now() - interval '2 minutes')"
            )
        )
        running_result = db.execute(
            text(
                "UPDATE jobs SET assessment_status = 'pending', "
                "assessment_started_at = NULL "
                "WHERE assessment_status = 'running' "
                "AND assessment_started_at < (now() - interval '5 minutes')"
            )
        )
        db.commit()
        running_count = running_result.rowcount or 0
        pending_count = pending_result.rowcount or 0
        total = running_count + pending_count
        if total:
            log.info(
                "sweep_orphans: recovered %d stuck assessments "
                "(%d pending->idle, %d running->pending)",
                total,
                pending_count,
                running_count,
            )
        return total
    finally:
        db.close()
