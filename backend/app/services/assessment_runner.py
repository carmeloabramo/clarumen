"""Assessment execution — runs one claimed assessment to a terminal
job state.

Stage 0 of the throughput design (decisions log 2026-06-06) split the
old BackgroundTasks runner in two:

- **Queue mechanics** (claiming, per-account + global concurrency,
  fairness, lease/reaper recovery) live in
  `services/assessment_queue.py` and are driven by the dedicated
  worker process (`app/worker.py`). The API only enqueues.
- **Execution** (budget gate → Opus call → parse → persist) lives
  here, unchanged in substance from the original runner.

Transaction contract: `run_to_terminal` STAGES all job-row writes on
the caller's session and does not commit. The worker commits these
together with the queue row's terminal state (one transaction), so a
worker death can never leave a succeeded job behind a live lease —
the reaper would re-run it and burn a duplicate Opus call.

Two non-obvious details preserved from the original runner:

1. **Budget gate inside the worker**, not just at the HTTP layer. A
   user who already burned the daily Opus budget must not have queued
   jobs fire anyway — they land at `failed` with a clear error.

2. **`assessment_at` uses Python wall-clock**, not `func.now()`.
   Postgres NOW() returns transaction_start_time; the worker's
   transaction opens before the 60-110s LLM call, so NOW() would skew
   the completion timestamp by the whole call duration. See decisions
   log 2026-05-17 "0061 saga".
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

from app.agents import LLMError, assessor
from app.agents.assessor import AssessmentSchemaError
from app.models.job import Job, JobEvent
from app.schemas.assessment import Assessment, ValidationError, render_markdown
from app.services import budget as budget_service
from app.services import profile_signals
from app.services.analytics import track

log = logging.getLogger(__name__)

# User-facing error strings. Kept short — they render inline in the
# JobDetail assessment slot, so length is a UX cost.
_ERROR_BUDGET = "Daily LLM budget reached. Try again tomorrow or contact support."
_ERROR_LLM = "Assessment service temporarily unavailable. Click Retry to try again."
_ERROR_SCHEMA = "Assessment came back malformed. Click Retry to try again."
_ERROR_UNKNOWN = "Unexpected error during assessment. Click Retry to try again."
_ERROR_GONE = "Job no longer exists."


def run_to_terminal(db, account_id: UUID, job_id: UUID) -> tuple[bool, str | None]:
    """Execute one claimed assessment to a terminal job state.

    Returns (succeeded, user_facing_error). All job-row writes are
    staged on the session, NOT committed — the worker commits them in
    one transaction with the queue finalize. Raises nothing by
    design: every failure mode maps to (False, error).
    """
    job = db.get(Job, job_id)
    if job is None or job.account_id != account_id:
        # Deleted between enqueue and claim (or a cascade got it). The
        # queue row will be finalized failed; there is no job row to
        # mirror onto.
        log.warning("run_to_terminal: job %s not found or owner mismatch", job_id)
        return False, _ERROR_GONE

    # Budget gate inside the worker, not just at the HTTP layer.
    try:
        budget_service.check(db, account_id)
    except Exception:
        _stage_failed(job, _ERROR_BUDGET)
        track(
            "job_assessment_auto_failed",
            account_id=account_id,
            properties={"reason": "budget_exceeded"},
        )
        return False, _ERROR_BUDGET

    track("job_assessment_auto_fired", account_id=account_id)

    # The actual LLM call (~60-110s, Opus).
    try:
        raw = assessor.assess_job(db, account_id, job.raw_text)
    except AssessmentSchemaError as e:
        # Both attempts parsed but neither matched the schema.
        log.warning("Assessment schema invalid for job %s: %s", job_id, e)
        _stage_failed(job, _ERROR_SCHEMA)
        track(
            "job_assessment_auto_failed",
            account_id=account_id,
            properties={"reason": "schema_invalid"},
        )
        return False, _ERROR_SCHEMA
    except LLMError as e:
        log.warning("LLM call failed for job %s: %s", job_id, e)
        _stage_failed(job, _ERROR_LLM)
        track(
            "job_assessment_auto_failed",
            account_id=account_id,
            properties={"reason": "llm_error"},
        )
        return False, _ERROR_LLM
    except Exception as e:
        log.exception("Unexpected error during assessment for job %s", job_id)
        _stage_failed(job, _ERROR_UNKNOWN)
        track(
            "job_assessment_auto_failed",
            account_id=account_id,
            properties={"reason": "unknown", "error_type": type(e).__name__},
        )
        return False, _ERROR_UNKNOWN

    # Parse + render. Mirrors the synchronous path in api/jobs.py so
    # the persisted shape is identical.
    try:
        parsed = Assessment.model_validate(raw)
    except ValidationError as e:
        log.warning("Assessment schema invalid for job %s: %s", job_id, e)
        _stage_failed(job, _ERROR_SCHEMA)
        track(
            "job_assessment_auto_failed",
            account_id=account_id,
            properties={"reason": "schema_invalid"},
        )
        return False, _ERROR_SCHEMA

    job.assessment_json = parsed.model_dump()
    job.assessment_md = render_markdown(parsed)
    job.fit_score = parsed.overall.fit_score
    job.tier = parsed.overall.tier
    job.cv_variant_used = parsed.overall.recommended_cv_slot
    job.assessment_status = "succeeded"
    # Python wall-clock — NOT func.now() / SELECT NOW(). See module
    # docstring detail #2.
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

    _record_gap_signal(db, account_id, job, parsed)

    track(
        "job_assessment_auto_succeeded",
        account_id=account_id,
        properties={"fit_score": job.fit_score, "tier": job.tier},
    )
    # P4 dead-metric fix: services/funnel.py::weekly_cohorts counts
    # 'job_assessed', but nothing ever emitted it — the Assessment column
    # in /admin/analytics read 0 forever. This runner is the single
    # completion choke point for BOTH the auto-queue (POST /jobs) and the
    # manual re-assess (POST /jobs/{id}/assess enqueues into the same
    # queue), so one emit here is complete. The auto_* events above stay
    # as pipeline diagnostics.
    track(
        "job_assessed",
        account_id=account_id,
        properties={"fit_score": job.fit_score, "tier": job.tier},
    )
    return True, None


def _record_gap_signal(db, account_id: UUID, job: Job, parsed: Assessment) -> None:
    """Cross-tab learning: blocker and soft gaps, so the nightly pass can spot
    the ones that recur across roles the user wants. Nice-to-have gaps are
    noise at this level and are left out."""
    gaps = [
        {
            "requirement": profile_signals.clip(g.requirement, 200),
            "severity": g.severity,
            "what_is_missing": profile_signals.clip(g.what_is_missing, 300),
        }
        for g in parsed.gaps
        if g.severity in ("blocker", "soft")
    ][:6]
    if not gaps:
        return
    profile_signals.record(
        db,
        account_id,
        source="assessment",
        source_id=job.id,
        kind="assessment_gaps",
        replace_pending=True,
        payload={
            "title": profile_signals.clip(job.title, 200),
            "company": profile_signals.clip(job.company, 200),
            "fit_score": job.fit_score,
            "tier": job.tier,
            "gaps": gaps,
        },
    )


def _stage_failed(job: Job, error_message: str) -> None:
    """Stage a `failed` transition with a user-facing error. No
    commit — see the module's transaction contract."""
    job.assessment_status = "failed"
    job.assessment_error = error_message
