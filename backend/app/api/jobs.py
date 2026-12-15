import logging
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import (
    LLM_USER_FACING_ERROR,
    BudgetExceeded,
    LLMError,
    cover_letter,
    cv_provenance,
    interview,
    normalizer,
    tailoring,
)
from app.api.artifacts import serve_artifact
from app.api.deps import (
    _quota_detail,
    account_in_good_standing,
    current_account,
    current_account_id,
    require_good_standing,
    require_paid,
)
from app.db import get_db
from app.models.account import Account
from app.models.job import Job, JobEvent

# Assessment schema imports moved to app/services/assessment_runner.py
# along with the LLM call. This module just enqueues now.
from app.services import (
    assessment_queue,
    cv_header,
    injection_filter,
    job_dedup,
    job_outcomes,
    pdf,
    profile_signals,
    rate_limit,
    url_fetch,
)
from app.services.job_outcomes import OutcomeReason, PassDriver
from app.services.match_score import compute_match_score
from app.services.quotas import QuotaExceeded, is_free, reserve_quota
from app.services.url_safety import safe_http_url

log = logging.getLogger(__name__)

# Same posture as LLM_USER_FACING_ERROR (P0 #13 sweep): raw PDFError text
# can carry file paths / library internals — log it, never return it.
PDF_USER_FACING_ERROR = "Document rendering failed. Please try again in a moment."

router = APIRouter(prefix="/jobs", tags=["jobs"])

VALID_STATUS = {"to_assess", "applied", "interview", "offer", "rejected"}


class JobOut(BaseModel):
    id: UUID
    title: str
    company: str
    location: str
    source_url: str
    status: str
    comp_min: float | None
    comp_max: float | None
    currency: str | None
    fit_score: int | None
    tier: str | None
    # Bucket B B24 — 0-100 numeric match score derived from assessment_json.
    # See backend/app/services/match_score.py for the formula. None when the
    # assessment hasn't run yet or the payload is malformed; never invented.
    match_score: int | None
    cv_variant_used: str | None
    energy_rating: int | None
    notes: str
    created_at: datetime
    applied_at: datetime | None
    # Assessment lifecycle (migration 0060). Exposed in the list endpoint
    # so the Kanban can render an in-flight indicator without a second
    # round-trip per card. `Literal` matches the DB CHECK constraint —
    # if a stale migration ever writes an invalid value, Pydantic
    # raises a clean serialisation error instead of leaking garbage to
    # the frontend.
    assessment_status: Literal["idle", "pending", "running", "succeeded", "failed"]
    assessment_at: datetime | None
    assessment_error: str | None
    # Outcome record (migration 0201, plan Step 1). `rejected_at` was
    # write-only for two years — never in JobOut, never exported.
    rejected_at: datetime | None
    outcome_reason: OutcomeReason | None
    pass_driver: PassDriver | None
    outcome_note: str | None
    outcome_recorded_at: datetime | None

    @classmethod
    def from_model(cls, j: Job) -> "JobOut":
        return cls(
            id=j.id,
            title=j.title,
            company=j.company,
            location=j.location,
            source_url=j.source_url,
            status=j.status,
            comp_min=float(j.comp_min) if j.comp_min is not None else None,
            comp_max=float(j.comp_max) if j.comp_max is not None else None,
            currency=j.currency,
            fit_score=j.fit_score,
            tier=j.tier,
            match_score=compute_match_score(j.assessment_json),
            cv_variant_used=j.cv_variant_used,
            energy_rating=j.energy_rating,
            notes=j.notes,
            created_at=j.created_at,
            applied_at=j.applied_at,
            assessment_status=j.assessment_status,
            assessment_at=j.assessment_at,
            assessment_error=j.assessment_error,
            rejected_at=j.rejected_at,
            outcome_reason=j.outcome_reason,
            pass_driver=j.pass_driver,
            outcome_note=j.outcome_note,
            outcome_recorded_at=j.outcome_recorded_at,
        )


class JobDetailOut(JobOut):
    raw_text: str
    normalized_json: dict[str, Any] | None
    assessment_json: dict[str, Any] | None
    assessment_md: str
    tailored_cv_md: str
    tailored_cv_pdf_path: str | None
    tailored_cv_docx_path: str | None
    tailored_cv_pages: int | None
    interview_prep_md: str
    cover_letter_md: str | None
    cover_letter_pdf_path: str | None
    cover_letter_docx_path: str | None
    detected_language: str | None
    # 1-based position among pending queue rows (Stage 0.5 expected-wait
    # affordance). None unless assessment_status == "pending".
    queue_position: int | None = None
    # Per-role tailoring placement overrides ({career_role_id: state});
    # the TailoringView panel initializes from this stored value.
    role_placements: dict[str, str] | None = None
    # Claim provenance (migration 0202, plan Step 3): the verifier's read
    # with its summary counts, and whether the tailored markdown has changed
    # since it was checked (derived here, never stored).
    cv_provenance: dict[str, Any] | None = None
    cv_provenance_stale: bool = False

    @classmethod
    def from_model(  # type: ignore[override]
        cls, j: Job, queue_position: int | None = None
    ) -> "JobDetailOut":
        base = JobOut.from_model(j).model_dump()
        prov = _provenance_out(j)
        return cls(
            **base,
            queue_position=queue_position,
            cv_provenance=prov,
            cv_provenance_stale=(
                prov is not None
                and prov.get("source_md_sha256") != cv_provenance.sha256_of(j.tailored_cv_md)
            ),
            raw_text=j.raw_text,
            normalized_json=j.normalized_json,
            assessment_json=j.assessment_json,
            assessment_md=j.assessment_md,
            tailored_cv_md=j.tailored_cv_md,
            tailored_cv_pdf_path=j.tailored_cv_pdf_path,
            tailored_cv_docx_path=j.tailored_cv_docx_path,
            tailored_cv_pages=j.tailored_cv_pages,
            interview_prep_md=j.interview_prep_md,
            cover_letter_md=j.cover_letter_md,
            cover_letter_pdf_path=j.cover_letter_pdf_path,
            cover_letter_docx_path=j.cover_letter_docx_path,
            detected_language=j.detected_language,
            role_placements=j.role_placements,
        )


_MAX_PASTED_JD_CHARS = 50_000  # Pre-launch P0 #10: cap pasted JD blobs to
                               # keep LLM cost bounded. A 50k-char JD is
                               # already 10× the longest legitimate posting;
                               # anything above is paste error or abuse.


class JobCreate(BaseModel):
    source_url: str = Field(default="", max_length=2000)
    raw_text: str = Field(min_length=10, max_length=_MAX_PASTED_JD_CHARS)
    # The user saw "already in your list" and chose to add it anyway.
    allow_duplicate: bool = False

    @field_validator("source_url")
    @classmethod
    def _source_url_is_link_safe(cls, v: str) -> str:
        # Rendered as an <a href> on the job page. Normalised, not rejected:
        # a junk link must not stop the job being added.
        return safe_http_url(v)


class ExtractUrlRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


class ExtractUrlResponse(BaseModel):
    # `ok=False` carries a machine-readable `reason` the frontend maps to a
    # user hint (e.g. unsupported_source -> "paste the text instead"); it never
    # carries an internal error string. See services/url_fetch.py.
    ok: bool
    text: str = ""
    title: str | None = None
    company: str | None = None
    method: str | None = None
    reason: str | None = None
    truncated: bool = False


class StatusUpdate(BaseModel):
    status: str
    note: str | None = None
    # Optional outcome recorded in the same PATCH as the move (plan Step 1).
    # The status change never requires one; pairing rules are enforced by
    # services/job_outcomes.validate_outcome → 422.
    outcome_reason: OutcomeReason | None = None
    pass_driver: PassDriver | None = None
    outcome_note: str | None = Field(default=None, max_length=200)


class OutcomeUpdate(BaseModel):
    """Record or edit an outcome without changing the status."""

    outcome_reason: OutcomeReason
    pass_driver: PassDriver | None = None
    outcome_note: str | None = Field(default=None, max_length=200)


class JobUpdate(BaseModel):
    notes: str | None = None
    energy_rating: int | None = Field(default=None, ge=1, le=5)
    title: str | None = None
    company: str | None = None
    location: str | None = None
    # Comp is normally parsed from the ad by the normalizer at creation, but
    # many ads omit pay — these let the user record a range they learned
    # verbally / by email. Once set, _strategy_context surfaces them to the
    # offer-decision coach automatically. Note: update_job applies
    # model_dump(exclude_none=True), so sending null does NOT clear a value
    # already set — acceptable for the add-the-missing-range use case.
    comp_min: float | None = Field(default=None, ge=0)
    comp_max: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=8)

    @model_validator(mode="after")
    def _check_comp(self) -> "JobUpdate":
        if self.currency is not None:
            # Normalize to a stripped, uppercased code ("eur" -> "EUR"); an
            # empty/whitespace string becomes None so it is dropped by
            # exclude_none rather than overwriting the column with "".
            cleaned = self.currency.strip().upper()
            self.currency = cleaned or None
        if (
            self.comp_min is not None
            and self.comp_max is not None
            and self.comp_min > self.comp_max
        ):
            raise ValueError("comp_min cannot be greater than comp_max")
        return self


@router.get("", response_model=list[JobOut])
def list_jobs(
    status: str | None = None,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> list[JobOut]:
    stmt = select(Job).where(Job.account_id == aid)
    if status:
        stmt = stmt.where(Job.status == status)
    stmt = stmt.order_by(Job.created_at.desc())
    rows = db.execute(stmt).scalars().all()
    return [JobOut.from_model(j) for j in rows]


def _manual_source() -> str:
    """The `source` of a job added in the app. A dependency rather than a
    parameter so it never becomes a query parameter; the MCP server calls
    `create_job` directly with `source="mcp"` (app/mcp_server.py)."""
    return "manual"


@router.post("", response_model=JobDetailOut)
def create_job(
    body: JobCreate,
    aid: UUID = Depends(current_account_id),
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
    source: str = Depends(_manual_source),
) -> JobDetailOut:
    rate_limit.check(aid)
    # Same posting already in the list (by link): refuse before the allowance
    # is reserved or the LLM runs. 409 carries the existing job so both the
    # app and the MCP tool can point at it (services/job_dedup.py).
    if not body.allow_duplicate:
        dup = job_dedup.find_by_url(db, aid, body.source_url)
        if dup is not None:
            raise HTTPException(status_code=409, detail=dup.detail())
    # Free-tier quota (lifetime allowance; default in quotas._FREE_LIMITS,
    # admin-editable). Claimed BEFORE the LLM
    # call; the increment rides the same transaction, so a failure below
    # rolls it back and the user is not charged for an add that never landed.
    try:
        reserve_quota(db, aid, "jobs", account=account)
    except QuotaExceeded as e:
        raise HTTPException(status_code=402, detail=_quota_detail(e)) from e
    try:
        normalized = normalizer.normalize_ad(db, aid, body.raw_text)
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=e.payload()) from e
    except LLMError as e:
        log.warning("LLM normalize failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e

    # Same title + company added recently (pasted without a link, or from
    # another board). Raising rolls back the reserved allowance with the rest
    # of the transaction.
    if not body.allow_duplicate:
        dup = job_dedup.find_by_title_company(
            db, aid, normalized.get("title"), normalized.get("company")
        )
        if dup is not None:
            db.rollback()
            raise HTTPException(status_code=409, detail=dup.detail())

    detected = str(normalized.get("detected_language") or "").lower().strip() or None
    if detected and detected not in {"en", "it", "es", "fr", "de", "pt", "nl"}:
        detected = None  # ignore unrecognised codes rather than persisting noise

    job = Job(
        account_id=aid,
        title=str(normalized.get("title", ""))[:300],
        company=str(normalized.get("company", ""))[:200],
        location=str(normalized.get("location", ""))[:200],
        source_url=body.source_url,
        raw_text=body.raw_text,
        normalized_json=normalized,
        comp_min=normalized.get("comp_min"),
        comp_max=normalized.get("comp_max"),
        currency=(normalized.get("currency") or None),
        detected_language=detected,
        status="to_assess",
    )
    db.add(job)
    db.flush()
    db.add(JobEvent(job_id=job.id, event_type="created", payload_json={"source": source}))
    # Auto-queue the assessment. The row is born with
    # assessment_status='pending' (DB default); a dedicated worker
    # (app/worker.py) claims the queue row and transitions it through
    # running → succeeded/failed. Frontend polls. Enqueued in the SAME
    # transaction as the job INSERT — no "job exists but was never
    # queued" window (the gap the old BackgroundTasks add_task had).
    assessment_queue.enqueue(db, job_id=job.id, account_id=aid)
    db.commit()
    db.refresh(job)

    from app.services.analytics import track
    track(
        "job_created",
        account_id=aid,
        properties={"has_source_url": body.source_url is not None},
    )

    # queue_position intentionally omitted (None) here: the job is
    # pending, but the frontend polls GET /jobs/{id} within 4s and
    # picks the position up there — not worth a second count query in
    # the creation path.
    return JobDetailOut.from_model(job)


@router.post("/extract-url", response_model=ExtractUrlResponse)
def extract_url(
    body: ExtractUrlRequest,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
) -> ExtractUrlResponse:
    """Fetch a pasted job-ad URL server-side and return the extracted JD text
    so the frontend can prefill the paste box for the user to review.

    Read-only: this never writes a Job — POST /jobs still owns creation, and the
    extracted text flows back through it (and the normalizer's injection
    defenses) unchanged. Always returns HTTP 200; the outcome rides in the
    `ok`/`reason` fields so the endpoint can't be used as an SSRF probe oracle
    by reading status codes. Fetch guards live in services/url_fetch.py.

    Declared BEFORE GET /{job_id} so the literal path isn't captured as a UUID.
    """
    rate_limit.check(aid)
    r = url_fetch.fetch_job_ad(body.url)
    return ExtractUrlResponse(
        ok=r.ok,
        text=r.text,
        title=r.title,
        company=r.company,
        method=r.method,
        reason=r.reason,
        truncated=r.truncated,
    )


@router.get("/{job_id}", response_model=JobDetailOut)
def get_job(
    job_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> JobDetailOut:
    j = db.get(Job, job_id)
    if not j or j.account_id != aid:
        raise HTTPException(status_code=404, detail="Not found")
    # Queue position only while parked at pending — a running job has no
    # pending queue row and terminal states don't poll. One cheap
    # correlated count per poll tick (4s cadence).
    position = (
        assessment_queue.pending_position(db, j.id)
        if j.assessment_status == "pending"
        else None
    )
    return JobDetailOut.from_model(j, queue_position=position)


class NextStepSnoozeIn(BaseModel):
    kind: Literal["interview_prep", "follow_up", "decide"]


@router.post("/{job_id}/next-step/snooze", status_code=204)
def snooze_next_step(
    job_id: UUID,
    body: NextStepSnoozeIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Response:
    """"Done for now" on a Home next step: hide this job's step for the rule's
    snooze window (services/next_steps.SNOOZE_DAYS). A status change clears it."""
    from app.services import next_steps
    from app.services.analytics import track

    j = _job_for_account(db, job_id, aid)
    j.next_step_snoozed_until = datetime.now(UTC) + timedelta(
        days=next_steps.SNOOZE_DAYS[body.kind]
    )
    db.commit()
    track("next_step_snoozed", account_id=aid, properties={"kind": body.kind})
    return Response(status_code=204)


@router.patch("/{job_id}/status", response_model=JobOut)
def update_status(
    job_id: UUID,
    body: StatusUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> JobOut:
    if body.status not in VALID_STATUS:
        raise HTTPException(status_code=400, detail=f"Invalid status '{body.status}'")
    problem = job_outcomes.validate_outcome(body.status, body.outcome_reason, body.pass_driver)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    j = db.get(Job, job_id)
    if not j or j.account_id != aid:
        raise HTTPException(status_code=404, detail="Not found")
    prev = j.status
    j.status = body.status
    now = datetime.now(UTC)
    if body.status == "applied" and j.applied_at is None:
        j.applied_at = now
    if body.status == "rejected":
        j.rejected_at = now
    # Outcome record (plan Step 1). Any real move clears the previous
    # outcome — a re-opened job, or one that went Closed → Offer, has no
    # outcome until a new one is recorded. A reason in the same PATCH
    # writes it straight away (the inline chips do this).
    if prev != body.status:
        _clear_outcome(j)
        # A moved job is a new situation: its Home next step is re-evaluated.
        j.next_step_snoozed_until = None
    note = (body.outcome_note or "").strip() or None
    if body.outcome_reason is not None:
        _write_outcome(j, body.outcome_reason, body.pass_driver, note, now)
    db.add(JobEvent(
        job_id=j.id,
        event_type="status_change",
        payload_json={
            "from": prev,
            "to": body.status,
            "note": body.note,
            "reason": body.outcome_reason,
        },
    ))
    if body.outcome_reason is not None:
        _record_outcome_signal(db, aid, j, prev)
    db.commit()
    db.refresh(j)
    if note:
        _flag_outcome_note(db, aid, "PATCH /jobs/{id}/status", note)
    # Deferred import (docs/10-conventions.md): analytics after commit.
    from app.services.analytics import track

    if prev != body.status:
        track(
            "job_status_changed",
            account_id=aid,
            properties={"from": prev, "to": body.status},
        )
    if body.outcome_reason is not None:
        track(
            "job_outcome_recorded",
            account_id=aid,
            properties={
                "status": body.status,
                "reason": body.outcome_reason,
                "has_note": note is not None,
                "trigger": "status",
            },
        )
    return JobOut.from_model(j)


def _clear_outcome(j: Job) -> None:
    j.outcome_reason = None
    j.pass_driver = None
    j.outcome_note = None
    j.outcome_recorded_at = None


def _write_outcome(
    j: Job, reason: str, pass_driver: str | None, note: str | None, now: datetime
) -> None:
    j.outcome_reason = reason
    j.pass_driver = pass_driver if reason == "passed" else None
    j.outcome_note = note
    j.outcome_recorded_at = now


def _record_outcome_signal(db: Session, aid: UUID, j: Job, prev: str | None) -> None:
    """Cross-tab learning: an outcome and its reason is the clearest signal of
    what the user wants (or what the market says). Staged before commit."""
    profile_signals.record(
        db,
        aid,
        source="jobs",
        source_id=j.id,
        kind="job_outcome",
        replace_pending=True,
        payload={
            "title": profile_signals.clip(j.title, 200),
            "company": profile_signals.clip(j.company, 200),
            "from_status": prev,
            "status": j.status,
            "reason": j.outcome_reason,
            "pass_driver": j.pass_driver,
            "note": profile_signals.clip(j.outcome_note),
            "fit_score": j.fit_score,
            "tier": j.tier,
        },
    )


def _flag_outcome_note(db: Session, aid: UUID, endpoint: str, note: str) -> None:
    """Outcome notes are user-authored career data that reaches the coach
    (Step 4), so they pass the same injection filter as weekly reflections.
    Flag, never block."""
    matched = injection_filter.scan(note)
    if matched:
        injection_filter.flag(db, aid, endpoint, "outcome_note", note, matched)


@router.patch("/{job_id}/outcome", response_model=JobOut)
def set_outcome(
    job_id: UUID,
    body: OutcomeUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> JobOut:
    """Record or edit the outcome of a job already in a terminal column
    (Closed / Offer). JobDetail, the Closed view and Home's open loops use
    this; the board's inline chips use it too when the card was moved
    earlier without a reason."""
    j = _job_for_account(db, job_id, aid)
    if not job_outcomes.is_terminal(j.status):
        raise HTTPException(
            status_code=409,
            detail="Outcomes are recorded on closed roles and offers only.",
        )
    problem = job_outcomes.validate_outcome(j.status, body.outcome_reason, body.pass_driver)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    now = datetime.now(UTC)
    note = (body.outcome_note or "").strip() or None
    _write_outcome(j, body.outcome_reason, body.pass_driver, note, now)
    db.add(JobEvent(
        job_id=j.id,
        event_type="outcome_recorded",
        payload_json={
            "status": j.status,
            "reason": body.outcome_reason,
            "pass_driver": j.pass_driver,
        },
    ))
    _record_outcome_signal(db, aid, j, None)
    db.commit()
    db.refresh(j)
    if note:
        _flag_outcome_note(db, aid, "PATCH /jobs/{id}/outcome", note)
    from app.services.analytics import track

    track(
        "job_outcome_recorded",
        account_id=aid,
        properties={
            "status": j.status,
            "reason": body.outcome_reason,
            "has_note": note is not None,
            "trigger": "outcome",
        },
    )
    return JobOut.from_model(j)


@router.patch("/{job_id}", response_model=JobDetailOut)
def update_job(
    job_id: UUID,
    body: JobUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> JobDetailOut:
    j = db.get(Job, job_id)
    if not j or j.account_id != aid:
        raise HTTPException(status_code=404, detail="Not found")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(j, k, v)
    db.commit()
    db.refresh(j)
    return JobDetailOut.from_model(j)


@router.delete("/{job_id}")
def delete_job(
    job_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    j = db.get(Job, job_id)
    if not j or j.account_id != aid:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(j)
    db.commit()
    return {"ok": True}


# --- Assessment / Tailor / Interview prep / PDF -----------------------


def _job_for_account(db: Session, job_id: UUID, account_id: UUID) -> Job:
    j = db.get(Job, job_id)
    if not j or j.account_id != account_id:
        raise HTTPException(status_code=404, detail="Not found")
    return j


@router.post("/{job_id}/assess", response_model=JobDetailOut)
def assess(
    job_id: UUID,
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> JobDetailOut:
    """Refresh the assessment for a job.

    Re-queues an assessment for an already-existing job (the user's
    "Refresh assessment" button). It does NOT run the LLM call
    synchronously — the dedicated worker claims it, same code path
    the auto-queue on POST /jobs uses. Interactive priority: a
    deliberate click outranks burst-pasted batches in the claim order.

    **Paid-only.** docs/14-pricing.md has always specified "Re-assessment: 0 per
    month" on free — the initial auto-assess is part of the `jobs` add quota —
    but no gate implemented it, leaving the single most expensive metered agent
    (`assessor`, measured $0.087-0.100/call) unbounded for free accounts behind
    nothing but the 30/hr burst cap. This closes the documented intent; it is
    not a new pricing decision.
    """
    aid = account.id
    j = _job_for_account(db, job_id, aid)
    # A first assessment that failed (malformed reply, provider outage) is
    # not a re-assessment: the free plan paid for it with the job add, and
    # the failure message tells the user to click Retry. Refusing it left
    # free accounts with a job that could never be assessed (job f63f37fc,
    # 2026-12-15). Only a job that has never had an assessment qualifies.
    retry_of_failed_first = j.assessment_status == "failed" and j.assessment_json is None
    if is_free(account) and not retry_of_failed_first:
        raise HTTPException(
            status_code=402,
            detail={
                "code": "quota_exceeded",
                "kind": "reassessment",
                "used": 0,
                "limit": 0,
                "message": "Re-assessment is a Pro feature.",
            },
        )
    rate_limit.check(aid)
    # Bucket B B6 — per-account hour cap on top of the per-minute global cap.
    # Closes "burn budget via cheapest endpoint" by capping total LLM-triggering
    # POSTs to ~30/hr per account regardless of which heavy endpoint fires.
    rate_limit.check_keyed("heavy_llm", str(aid), max_calls=30, window_seconds=3600)
    if j.assessment_status == "running":
        # 2026-06-06 stuck-assessment fix: an unconditional reset here
        # would let a click during a live run double-fire the Opus call
        # (the in-flight task still finishes and writes over the row).
        raise HTTPException(
            status_code=409, detail="An assessment is already running for this job"
        )
    j.assessment_status = "pending"
    j.assessment_started_at = None
    j.assessment_error = None
    # Same transaction as the status mirror — no "pending but never
    # queued" window.
    assessment_queue.enqueue(
        db, job_id=j.id, account_id=aid, priority=assessment_queue.PRIORITY_INTERACTIVE
    )
    db.commit()
    db.refresh(j)
    return JobDetailOut.from_model(j)


class TailorBody(BaseModel):
    variant: str
    # Optional per-call override of the user's default cv_language. The
    # frontend confirmation modal sets this when the user picks the JD's
    # language for a specific tailoring / cover-letter call. When omitted,
    # the agent falls back to account.cv_language.
    target_language: str | None = Field(default=None, pattern="^(en|it|es|fr|de|pt|nl)$")
    # Template used for the post-tailor auto-render (page measurement). The
    # frontend passes its current template selection so the measured count
    # matches what the user will actually download.
    template_key: str = "executive_bold"
    # Role-detail boundary for this run. None = the prompt's ~12-year
    # default. With "drop", roles older than the cutoff are omitted entirely
    # (the user's explicit choice — see _ROLE_CUTOFF_DROP in agents/tailoring).
    role_cutoff_years: int | None = Field(default=None, ge=2, le=40)
    older_roles: Literal["fold", "drop"] = "fold"
    # Free-text preferences for this run ("emphasise fintech", "keep to one
    # page"). Emphasis-steering only — the prompt framing locks fabrication.
    instructions: str | None = Field(default=None, max_length=500)
    # Per-role placement overrides ({career_role_id: main|other|exclude}).
    # Provided → persisted to the job and used; omitted → the job's stored
    # placements apply. Empty dict clears them.
    role_placements: dict[str, Literal["main", "other", "exclude"]] | None = None


class TailorResp(BaseModel):
    markdown: str
    # Measured page count from the post-tailor auto-render; None when the
    # PDF render failed (markdown is still returned and usable).
    pages: int | None = None


@router.post("/{job_id}/tailor", response_model=TailorResp)
def tailor(
    job_id: UUID,
    body: TailorBody,
    aid: UUID = Depends(current_account_id),
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> TailorResp:
    rate_limit.check(aid)
    j = _job_for_account(db, job_id, aid)
    # Free-tier quota (lifetime allowance, admin-editable). After the
    # ownership check so a wrong job_id 404s rather than burning quota.
    try:
        reserve_quota(db, aid, "apps", account=account)
    except QuotaExceeded as e:
        raise HTTPException(status_code=402, detail=_quota_detail(e)) from e
    if body.instructions:
        matched = injection_filter.scan(body.instructions)
        if matched:
            injection_filter.flag(
                db, aid, "POST /jobs/{id}/tailor", "instructions", body.instructions, matched
            )
    if body.role_placements is not None:
        # Persist the panel's choices so condense + re-tailor reuse them
        # ({} clears). Omitted field = keep whatever the job already has.
        j.role_placements = body.role_placements or None
    try:
        md = tailoring.tailor_cv(
            db, aid, j.raw_text, body.variant,
            target_language=body.target_language,
            role_cutoff_years=body.role_cutoff_years,
            older_roles=body.older_roles,
            instructions=body.instructions,
            assessment_json=j.assessment_json,
            target_title=(j.title or "").strip() or None,
            role_placements=j.role_placements,
        )
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=e.payload()) from e
    except LLMError as e:
        log.warning("Tailor failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e
    profile_signals.seal_pending_edit(db, j.account_id, kind="tailored_cv_edited", source_id=j.id)
    j.tailored_cv_md = md.strip()
    j.cv_variant_used = body.variant
    # Persisted even when the render below fails — this records the user's
    # template choice for the job, which the cover-letter renderer follows.
    j.cv_template_used = body.template_key
    # Regenerated markdown invalidates any previously rendered PDF/DOCX —
    # those files were built from the prior content and would silently
    # surface as "Download" buttons on next page load if not cleared.
    j.tailored_cv_pdf_path = None
    j.tailored_cv_docx_path = None
    j.tailored_cv_pages = None
    # Verified-length step: render immediately (no LLM call, cheap) so the
    # response carries a measured page count and the frontend can offer or
    # auto-trigger condense without a separate render round-trip. A render
    # failure must not lose the tailored markdown — degrade to pages=None.
    pages: int | None = None
    try:
        path, pages, _fill, _ltext = pdf.render_cv(
            account_id=aid, job_id=j.id,
            markdown=j.tailored_cv_md, template_key=body.template_key,
        )
        j.tailored_cv_pdf_path = path
        j.tailored_cv_pages = pages
    except pdf.PDFError as e:
        log.warning("post-tailor auto-render failed for job %s: %s", j.id, e)
    db.add(JobEvent(
        job_id=j.id, event_type="tailored",
        payload_json={
            "variant": body.variant,
            "role_cutoff_years": body.role_cutoff_years,
            "older_roles": body.older_roles,
            "has_instructions": bool(body.instructions),
            "pages": pages,
        },
    ))
    db.commit()

    from app.services.analytics import track
    track(
        "job_tailored",
        account_id=aid,
        properties={"variant": body.variant},
    )

    return TailorResp(markdown=j.tailored_cv_md, pages=pages)


#: Ceiling for a hand-edited CV or cover letter. A two-page CV is ~6–8k
#: characters; this is an order of magnitude above that. Without a cap the
#: body could be megabytes, and every render of it is CPU-bound layout work.
_MAX_DOCUMENT_MD_CHARS = 100_000


def _check_render_rate(aid: UUID) -> None:
    """Per-account cap on document renders (WeasyPrint / pandoc are CPU-bound
    and were unmetered). Its own bucket, well above what the editor's
    debounced auto-render can produce, so it never competes with the LLM
    call limit."""
    rate_limit.check_keyed(
        "doc_render", str(aid), max_calls=90, window_seconds=60,
        detail="Too many document renders. Wait a moment and try again.",
    )


class TailoredCVUpdate(BaseModel):
    markdown: str = Field(max_length=_MAX_DOCUMENT_MD_CHARS)


@router.put("/{job_id}/tailored-cv")
def update_tailored_cv(
    job_id: UUID,
    body: TailoredCVUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    j = _job_for_account(db, job_id, aid)
    profile_signals.record_edit(
        db,
        aid,
        kind="tailored_cv_edited",
        source_id=j.id,
        before=j.tailored_cv_md,
        after=body.markdown,
        context={"title": profile_signals.clip(j.title, 200)},
    )
    j.tailored_cv_md = body.markdown
    # Manual edit invalidates the previously rendered files (same reason as
    # in /tailor — see the comment there).
    j.tailored_cv_pdf_path = None
    j.tailored_cv_docx_path = None
    j.tailored_cv_pages = None
    db.commit()
    return {"ok": True}


class CvRenderBody(BaseModel):
    format: Literal["pdf", "docx"]
    template_key: str = "executive_bold"
    # Set by the editor's debounced auto-render. Suppresses the per-render
    # JobEvent so background re-renders don't flood the activity log.
    auto: bool = False


class CoverLetterRenderBody(BaseModel):
    format: Literal["pdf", "docx"]
    # Set by the editor's debounced auto-render (PDF only). Suppresses the
    # per-render JobEvent so background re-renders don't flood the activity log.
    auto: bool = False


@router.post("/{job_id}/cv/render")
def render_cv_unified(
    job_id: UUID,
    body: CvRenderBody,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    j = _job_for_account(db, job_id, aid)
    _check_render_rate(aid)
    if not j.tailored_cv_md.strip():
        raise HTTPException(status_code=400, detail="No tailored CV markdown to render")
    pages: int | None = None
    try:
        if body.format == "pdf":
            path, pages, _fill, _ltext = pdf.render_cv(
                account_id=aid,
                job_id=j.id,
                markdown=j.tailored_cv_md,
                template_key=body.template_key,
            )
            j.tailored_cv_pdf_path = path
            j.tailored_cv_pages = pages
            j.cv_template_used = body.template_key
            if not body.auto:
                db.add(JobEvent(
                    job_id=j.id, event_type="pdf_rendered",
                    payload_json={"template": body.template_key, "kind": "cv", "pages": pages},
                ))
        else:
            path = pdf.render_cv_docx(
                account_id=aid, job_id=j.id, markdown=j.tailored_cv_md,
                template_key=body.template_key,
            )
            j.tailored_cv_docx_path = path
            db.add(JobEvent(
                job_id=j.id, event_type="docx_rendered",
                payload_json={"kind": "cv", "template": body.template_key},
            ))
    except pdf.PDFError as e:
        log.warning("%s render failed: %s", body.format.upper(), e, exc_info=True)
        raise HTTPException(status_code=500, detail=PDF_USER_FACING_ERROR) from e
    db.commit()
    return {"ok": True, "format": body.format, "path": path, "pages": pages}


class CondenseBody(BaseModel):
    # Optional — the pre-Stage-tailoring frontend POSTs an empty body; every
    # field defaults so `{}` (and a missing body, via the `| None` param
    # below) keeps working during the rollout window.
    template_key: str = "executive_bold"
    role_cutoff_years: int | None = Field(default=None, ge=2, le=40)
    older_roles: Literal["fold", "drop"] = "fold"
    instructions: str | None = Field(default=None, max_length=500)
    # Which auto-condense pass this is (frontend loop). attempt >= 2 makes
    # the steer state that a previous pass changed nothing and demand a
    # doubled cut — the 2026-06-07 telemetry showed identical 3->3 passes.
    attempt: int = Field(default=1, ge=1, le=3)
    # Same semantics as TailorBody.role_placements.
    role_placements: dict[str, Literal["main", "other", "exclude"]] | None = None


class CondenseResp(BaseModel):
    markdown: str
    # Page count of the condensed output, measured by this endpoint's own
    # verification render. None only if that render failed.
    pages: int | None = None


@router.post("/{job_id}/cv/condense", response_model=CondenseResp)
def condense_tailored_cv(
    job_id: UUID,
    body: CondenseBody | None = None,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    db: Session = Depends(get_db),
) -> CondenseResp:
    """Compress the current tailored CV to ≤2 pages, preserving every role
    (no employment gaps) unless an explicit drop cutoff says otherwise.
    Verified: renders its own output and returns the measured page count —
    the 2026-06-07 field failure was a condense pass that nobody re-measured
    (still 3 pages)."""
    rate_limit.check(aid)
    body = body or CondenseBody()
    j = _job_for_account(db, job_id, aid)
    current = (j.tailored_cv_md or "").strip()
    if not current:
        raise HTTPException(status_code=400, detail="No tailored CV to condense")
    if j.tailored_cv_pages is None:
        raise HTTPException(
            status_code=400,
            detail="Render the CV to a PDF first so its page count can be measured",
        )
    if body.instructions:
        matched = injection_filter.scan(body.instructions)
        if matched:
            injection_filter.flag(
                db, aid, "POST /jobs/{id}/cv/condense", "instructions",
                body.instructions, matched,
            )
    # Fresh measurement before spending an LLM call: the stored page count
    # can be stale, and only a fresh render yields the last-page fill that
    # upgrades the cut steer from a percentage to a line count.
    pages_now: int = j.tailored_cv_pages
    fill_now: float | None = None
    ltext_now: str | None = None
    try:
        path_now, pages_now, fill_now, ltext_now = pdf.render_cv(
            account_id=aid, job_id=j.id,
            markdown=current, template_key=body.template_key,
        )
        j.tailored_cv_pdf_path = path_now
        j.tailored_cv_pages = pages_now
    except pdf.PDFError as e:
        # Degrade to the stored count + pct steer; don't block the condense.
        log.warning("pre-condense measurement render failed for job %s: %s", j.id, e)
    if pages_now <= 2:
        # Already fits — stored count was stale. No LLM call to make.
        db.commit()
        return CondenseResp(markdown=j.tailored_cv_md, pages=pages_now)
    if body.role_placements is not None:
        j.role_placements = body.role_placements or None
    try:
        md = tailoring.condense_cv(
            db, aid, j.raw_text, current, pages_now,
            last_page_fill=fill_now,
            last_page_text=ltext_now,
            attempt=body.attempt,
            role_cutoff_years=body.role_cutoff_years,
            older_roles=body.older_roles,
            instructions=body.instructions,
            target_title=(j.title or "").strip() or None,
            role_placements=j.role_placements,
        )
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=e.payload()) from e
    except LLMError as e:
        log.warning("Condense failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e
    profile_signals.seal_pending_edit(db, j.account_id, kind="tailored_cv_edited", source_id=j.id)
    j.tailored_cv_md = md.strip()
    j.cv_template_used = body.template_key
    j.tailored_cv_pdf_path = None
    j.tailored_cv_docx_path = None
    j.tailored_cv_pages = None
    # Verification render: measure what the condense actually produced. Same
    # degrade-don't-fail posture as the post-tailor render.
    pages: int | None = None
    try:
        path, pages, _fill, _ltext = pdf.render_cv(
            account_id=aid, job_id=j.id,
            markdown=j.tailored_cv_md, template_key=body.template_key,
        )
        j.tailored_cv_pdf_path = path
        j.tailored_cv_pages = pages
    except pdf.PDFError as e:
        log.warning("post-condense verification render failed for job %s: %s", j.id, e)
    db.add(JobEvent(
        job_id=j.id, event_type="condensed",
        payload_json={"from_pages": pages_now, "to_pages": pages, "attempt": body.attempt},
    ))
    db.commit()
    return CondenseResp(markdown=j.tailored_cv_md, pages=pages)


def _provenance_out(j: Job) -> dict[str, Any] | None:
    if not j.cv_provenance:
        return None
    return {**j.cv_provenance, "summary": cv_provenance.summarise(j.cv_provenance)}


class ProvenanceBody(BaseModel):
    # Analytics only: what fired the check.
    trigger: Literal["tailor", "condense", "manual"] = "manual"


@router.post("/{job_id}/cv/provenance")
def check_provenance(
    job_id: UUID,
    body: ProvenanceBody | None = None,
    aid: UUID = Depends(current_account_id),
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run the claim-provenance verifier over the current tailored CV and
    store its read (plan Step 3). A second pass after tailoring returns —
    tailoring latency does not move. Budget-gated like every interactive
    call; no quota (it is a check on an output the user already paid for).
    No AuthEvent / moderation row: this is a quality signal, not a
    security one — the analytics event carries the metric."""
    rate_limit.check(aid)
    j = _job_for_account(db, job_id, aid)
    if not (j.tailored_cv_md or "").strip():
        raise HTTPException(status_code=409, detail="Tailor a CV first.")
    try:
        result = cv_provenance.check_cv_provenance(db, aid, j.tailored_cv_md)
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=e.payload()) from e
    except LLMError as e:
        log.warning("Provenance check failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e
    summary = result.pop("summary")
    j.cv_provenance = result
    db.commit()
    db.refresh(j)
    from app.services.analytics import track

    track(
        "cv_provenance_checked",
        account_id=aid,
        properties={
            "bullets": summary["bullets"],
            "unsourced": summary["unsourced"],
            "overreach": summary["overreach"],
            "trigger": (body.trigger if body else "manual"),
        },
    )
    return {**j.cv_provenance, "summary": summary}


class CoverLetterUpdate(BaseModel):
    markdown: str = Field(max_length=_MAX_DOCUMENT_MD_CHARS)


@router.put("/{job_id}/cover-letter")
def update_cover_letter(
    job_id: UUID,
    body: CoverLetterUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    j = _job_for_account(db, job_id, aid)
    profile_signals.record_edit(
        db,
        aid,
        kind="cover_letter_edited",
        source_id=j.id,
        before=j.cover_letter_md,
        after=body.markdown,
        context={"title": profile_signals.clip(j.title, 200)},
    )
    j.cover_letter_md = body.markdown
    # Manual edit invalidates the previously rendered files (same reason as
    # in /tailor — see the comment there).
    j.cover_letter_pdf_path = None
    j.cover_letter_docx_path = None
    db.commit()
    return {"ok": True}


def _letter_chrome(account: Account, j: Job) -> dict[str, Any]:
    """Letterhead + sign-off fields for the cover-letter renderers, derived
    from the profile and the job record (render-time chrome — never stored
    in cover_letter_md). Sign-off language: the letter's stored generation
    language, falling back for legacy letters to the JD's detected language,
    then the account default."""
    lang = j.cover_letter_language or j.detected_language or account.cv_language or "en"
    return {
        "name": (account.name or "").strip() or None,
        "contact_bits": cv_header.contact_bits(account),
        "company": (j.company or "").strip() or None,
        "job_title": (j.title or "").strip() or None,
        "job_location": (j.location or "").strip() or None,
        "salutation": pdf.letter_salutation(lang),
        "signoff": pdf.letter_signoff(lang),
        "lang": lang,
    }


@router.post("/{job_id}/cover-letter/render")
def render_cover_letter_doc(
    job_id: UUID,
    body: CoverLetterRenderBody,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> dict:
    aid = account.id
    j = _job_for_account(db, job_id, aid)
    _check_render_rate(aid)
    md = (j.cover_letter_md or "").strip()
    if not md:
        raise HTTPException(status_code=400, detail="No cover letter markdown to render")
    try:
        if body.format == "pdf":
            path = pdf.render_cover_letter_pdf(
                account_id=aid, job_id=j.id, markdown=md,
                template_key=j.cv_template_used or "executive_bold",
                **_letter_chrome(account, j),
            )
            j.cover_letter_pdf_path = path
        else:
            path = pdf.render_cover_letter_docx(
                account_id=aid, job_id=j.id, markdown=md,
                template_key=j.cv_template_used or "executive_bold",
                **_letter_chrome(account, j),
            )
            j.cover_letter_docx_path = path
    except pdf.PDFError as e:
        log.warning("%s render failed: %s", body.format.upper(), e, exc_info=True)
        raise HTTPException(status_code=500, detail=PDF_USER_FACING_ERROR) from e
    if not body.auto:
        db.add(JobEvent(
            job_id=j.id,
            event_type=f"cover_letter_{body.format}_rendered",
            payload_json=None,
        ))
    db.commit()
    return {"ok": True, "format": body.format, "path": path}


@router.get("/{job_id}/cv.pdf")
def serve_cv_pdf(
    job_id: UUID,
    download: bool = False,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> Response:
    """Inline by default (iframe preview); `?download=1` for the explicit
    Download button. The cover-letter PDF route mirrors this; the DOCX
    routes stay attachment-only — they have no preview surface.

    The column now holds an object *key*, not a path — `serve_artifact`
    presigned-redirects to R2 (prod) or streams the bytes (local dev)."""
    j = _job_for_account(db, job_id, account.id)
    if not j.tailored_cv_pdf_path:
        raise HTTPException(status_code=404, detail="No PDF rendered yet")
    name = pdf.candidate_filename(account.name, j.company, "CV", "pdf")
    return serve_artifact(
        j.tailored_cv_pdf_path, pdf.PDF_MIME, name,
        disposition="attachment" if download else "inline",
        frameable=not download,
    )


@router.get("/{job_id}/cv.docx")
def serve_cv_docx(
    job_id: UUID,
    account: Account = Depends(current_account),
    _paid: object = Depends(require_paid()),
    db: Session = Depends(get_db),
) -> Response:
    j = _job_for_account(db, job_id, account.id)
    if not j.tailored_cv_docx_path:
        raise HTTPException(status_code=404, detail="No DOCX rendered yet")
    name = pdf.candidate_filename(account.name, j.company, "CV", "docx")
    return serve_artifact(j.tailored_cv_docx_path, pdf.DOCX_MIME, name)


@router.get("/{job_id}/cover-letter.pdf")
def serve_cover_letter_pdf(
    job_id: UUID,
    download: bool = False,
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> Response:
    """Inline by default for the CoverLetterView iframe preview;
    `?download=1` for the explicit Download button — same contract as
    `serve_cv_pdf` above."""
    j = _job_for_account(db, job_id, account.id)
    if not j.cover_letter_pdf_path:
        raise HTTPException(status_code=404, detail="No PDF rendered yet")
    name = pdf.candidate_filename(account.name, j.company, "cover_letter", "pdf")
    return serve_artifact(
        j.cover_letter_pdf_path, pdf.PDF_MIME, name,
        disposition="attachment" if download else "inline",
        frameable=not download,
    )


@router.get("/{job_id}/cover-letter.docx")
def serve_cover_letter_docx(
    job_id: UUID,
    account: Account = Depends(current_account),
    _paid: object = Depends(require_paid()),
    db: Session = Depends(get_db),
) -> Response:
    j = _job_for_account(db, job_id, account.id)
    if not j.cover_letter_docx_path:
        raise HTTPException(status_code=404, detail="No DOCX rendered yet")
    name = pdf.candidate_filename(account.name, j.company, "cover_letter", "docx")
    return serve_artifact(j.cover_letter_docx_path, pdf.DOCX_MIME, name)


@router.post("/{job_id}/interview-prep", response_model=JobDetailOut)
def gen_interview_prep(
    job_id: UUID,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    _paid: object = Depends(require_paid()),
    db: Session = Depends(get_db),
) -> JobDetailOut:
    rate_limit.check(aid)
    j = _job_for_account(db, job_id, aid)
    try:
        md = interview.interview_prep(db, aid, j.raw_text, j.assessment_md or "")
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=e.payload()) from e
    except LLMError as e:
        log.warning("Interview prep failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e
    j.interview_prep_md = md.strip()
    db.add(JobEvent(job_id=j.id, event_type="interview_prep_generated", payload_json=None))
    db.commit()
    db.refresh(j)
    return JobDetailOut.from_model(j)


@router.post("/{job_id}/cover-letter", response_model=JobDetailOut)
def gen_cover_letter(
    job_id: UUID,
    body: TailorBody,
    account: Account = Depends(current_account),
    _sub: UUID = Depends(require_good_standing),
    db: Session = Depends(get_db),
) -> JobDetailOut:
    aid = account.id
    rate_limit.check(aid)
    j = _job_for_account(db, job_id, aid)
    try:
        md = cover_letter.write_cover_letter(
            db, aid, j.raw_text, body.variant, target_language=body.target_language
        )
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=e.payload()) from e
    except LLMError as e:
        log.warning("Cover letter failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e
    profile_signals.seal_pending_edit(db, j.account_id, kind="cover_letter_edited", source_id=j.id)
    j.cover_letter_md = md.strip()
    # The language the letter was actually written in — localizes the
    # renderer's sign-off (same resolution write_cover_letter uses).
    j.cover_letter_language = body.target_language or account.cv_language or "en"
    # Regenerated markdown invalidates any previously rendered PDF/DOCX —
    # those files were built from the prior content.
    j.cover_letter_pdf_path = None
    j.cover_letter_docx_path = None
    # Auto-render so the CoverLetterView preview shows without an extra
    # click. Same degrade-don't-fail posture as the post-tailor render: a
    # render failure must not lose the generated markdown — the response's
    # NULL cover_letter_pdf_path tells the frontend the preview isn't ready.
    try:
        j.cover_letter_pdf_path = pdf.render_cover_letter_pdf(
            account_id=aid, job_id=j.id, markdown=j.cover_letter_md,
            template_key=j.cv_template_used or "executive_bold",
            **_letter_chrome(account, j),
        )
    except pdf.PDFError as e:
        log.warning("post-generate cover-letter render failed for job %s: %s", j.id, e)
    db.add(
        JobEvent(
            job_id=j.id, event_type="cover_letter_generated", payload_json={"variant": body.variant}
        )
    )
    db.commit()
    db.refresh(j)

    from app.services.analytics import track
    track(
        "cover_letter_generated",
        account_id=aid,
        properties={"variant": body.variant},
    )

    return JobDetailOut.from_model(j)
