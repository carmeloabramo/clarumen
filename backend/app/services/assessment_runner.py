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
   pastes 20 jobs at once, only 2 fire at a time; the other 18 land at
   `pending` and the user (or a future trigger sweep) advances them.
   Today the sweep is implicit — a manual "Refresh" click on a stuck
   `pending` row re-enqueues it. A scheduled sweeper is deferred.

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
from datetime import datetime, timezone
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

# User-facing error strings. Kept short — they render inline in the
# JobDetail assessment slot, so length is a UX cost.
_ERROR_BUDGET = "Daily LLM budget reached. Try again tomorrow or contact support."
_ERROR_LLM = "Assessment service temporarily unavailable. Click Retry to try again."
_ERROR_SCHEMA = "Assessment came back malformed. Click Retry to try again."
_ERROR_UNKNOWN = "Unexpected error during assessment. Click Retry to try again."


def fire_assessment(account_id: UUID, job_id: UUID) -> None:
    """Run an assessment in the background.

    Called from FastAPI's BackgroundTasks. Opens its own DB session
    (the request session is already closed by the time this runs).
    Never raises — every failure mode lands cleanly in the row state.
    """
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if job is None or job.account_id != account_id:
            log.warning(
                "fire_assessment: job %s not found or owner mismatch", job_id
            )
            return

        # Concurrency gate. Leave the row at `pending`; manual refresh
        # or a future scheduled sweeper will re-trigger it.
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
            return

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
            return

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
            return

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
            return
        except Exception as e:
            log.exception("Unexpected error during assessment for job %s", job_id)
            _mark_failed(db, job, _ERROR_UNKNOWN)
            track(
                "job_assessment_auto_failed",
                account_id=account_id,
                properties={"reason": "unknown", "error_type": type(e).__name__},
            )
            return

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
            return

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
        job.assessment_at = datetime.now(timezone.utc)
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
    except Exception:
        # Last-resort guard: if anything escapes the per-branch handling,
        # don't crash the worker. Attempt to mark the row failed so the
        # user sees a Retry button next time.
        log.exception("fire_assessment: unexpected outer exception, job=%s", job_id)
        try:
            db.rollback()
            job = db.get(Job, job_id)
            if job is not None and job.assessment_status == "running":
                _mark_failed(db, job, _ERROR_UNKNOWN)
        except Exception:
            log.exception("fire_assessment: also failed to mark row failed")
    finally:
        db.close()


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
