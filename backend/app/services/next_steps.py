"""Home "next steps": up to three concrete actions from the job board.

Computed on every Home load from job state: no LLM, no nightly job, so the
list is always current. Rules, in priority order:

1. ``interview_prep``: the job is in Interview and has no prep doc yet. Paid
   accounts only, because generating prep is paid-only (`require_paid`); a free
   user would be sent to a paywall.
2. ``follow_up``: the job has sat in Applied for FOLLOW_UP_DAYS or more.
3. ``decide``: the fit report has been ready for DECIDE_DAYS or more and the
   job is still in To assess.

"Done for now" sets ``jobs.next_step_snoozed_until`` (migration 0281); any
status change clears it. Within a rule, the longest-waiting job comes first.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.job import Job, JobEvent

MAX_STEPS = 3
FOLLOW_UP_DAYS = 10
DECIDE_DAYS = 7
# How long "done for now" hides a job's step, per rule.
SNOOZE_DAYS = {"interview_prep": 7, "follow_up": 10, "decide": 7}
_RANK = {"interview_prep": 0, "follow_up": 1, "decide": 2}


def _entered_status_at(db: Session, jobs: list[Job]) -> dict[UUID, datetime]:
    """When each job last moved INTO its current status (latest status_change
    event whose `to` matches). `applied_at` is only set the first time, so a
    job re-opened later would look older than it is."""
    if not jobs:
        return {}
    want = {j.id: j.status for j in jobs}
    rows = db.execute(
        select(JobEvent.job_id, JobEvent.payload_json, JobEvent.created_at)
        .where(JobEvent.job_id.in_(list(want)), JobEvent.event_type == "status_change")
        .order_by(JobEvent.created_at.desc())
    ).all()
    out: dict[UUID, datetime] = {}
    for job_id, payload, created in rows:
        if job_id in out or not isinstance(payload, dict):
            continue
        if payload.get("to") == want[job_id]:
            out[job_id] = created
    return out


def _aware(ts: datetime | None) -> datetime | None:
    if ts is not None and ts.tzinfo is None:
        return ts.replace(tzinfo=UTC)
    return ts


def compute(
    db: Session, account_id: UUID, *, paid: bool, now: datetime | None = None
) -> list[dict[str, Any]]:
    now = now or datetime.now(UTC)
    jobs = list(
        db.execute(
            select(Job).where(
                Job.account_id == account_id,
                Job.status.in_(("to_assess", "applied", "interview")),
                or_(
                    Job.next_step_snoozed_until.is_(None),
                    Job.next_step_snoozed_until <= now,
                ),
            )
        ).scalars()
    )
    moved = _entered_status_at(db, [j for j in jobs if j.status in ("applied", "interview")])

    steps: list[tuple[int, datetime, dict[str, Any]]] = []
    for j in jobs:
        kind: str | None = None
        since: datetime | None = None
        if j.status == "interview" and paid and not (j.interview_prep_md or "").strip():
            kind = "interview_prep"
            since = moved.get(j.id) or _aware(j.updated_at)
        elif j.status == "applied":
            since = moved.get(j.id) or _aware(j.applied_at) or _aware(j.updated_at)
            if since and since <= now - timedelta(days=FOLLOW_UP_DAYS):
                kind = "follow_up"
        elif j.status == "to_assess" and j.assessment_status == "succeeded":
            since = _aware(j.assessment_at)
            if since and since <= now - timedelta(days=DECIDE_DAYS):
                kind = "decide"
        if kind is None or since is None:
            continue
        steps.append((
            _RANK[kind],
            since,
            {
                "job_id": str(j.id),
                "kind": kind,
                "title": j.title,
                "company": j.company,
                "days": max(0, (now - since).days),
            },
        ))
    steps.sort(key=lambda s: (s[0], s[1]))
    return [s[2] for s in steps[:MAX_STEPS]]
