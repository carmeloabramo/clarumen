from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_profile_id
from app.db import get_db
from app.models.job import Job, JobEvent
from app.services import llm, rate_limit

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
    cv_variant_used: str | None
    energy_rating: int | None
    notes: str
    created_at: datetime
    applied_at: datetime | None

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
            cv_variant_used=j.cv_variant_used,
            energy_rating=j.energy_rating,
            notes=j.notes,
            created_at=j.created_at,
            applied_at=j.applied_at,
        )


class JobDetailOut(JobOut):
    raw_text: str
    normalized_json: dict[str, Any] | None
    assessment_json: dict[str, Any] | None
    assessment_md: str
    tailored_cv_md: str
    tailored_cv_pdf_path: str | None
    interview_prep_md: str

    @classmethod
    def from_model(cls, j: Job) -> "JobDetailOut":  # type: ignore[override]
        base = JobOut.from_model(j).model_dump()
        return cls(
            **base,
            raw_text=j.raw_text,
            normalized_json=j.normalized_json,
            assessment_json=j.assessment_json,
            assessment_md=j.assessment_md,
            tailored_cv_md=j.tailored_cv_md,
            tailored_cv_pdf_path=j.tailored_cv_pdf_path,
            interview_prep_md=j.interview_prep_md,
        )


class JobCreate(BaseModel):
    source_url: str = Field(default="", max_length=2000)
    raw_text: str = Field(min_length=10)


class StatusUpdate(BaseModel):
    status: str
    note: str | None = None


class JobUpdate(BaseModel):
    notes: str | None = None
    energy_rating: int | None = Field(default=None, ge=1, le=5)
    title: str | None = None
    company: str | None = None
    location: str | None = None


@router.get("", response_model=list[JobOut])
def list_jobs(
    status: str | None = None,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> list[JobOut]:
    stmt = select(Job).where(Job.profile_id == pid)
    if status:
        stmt = stmt.where(Job.status == status)
    stmt = stmt.order_by(Job.created_at.desc())
    rows = db.execute(stmt).scalars().all()
    return [JobOut.from_model(j) for j in rows]


@router.post("", response_model=JobDetailOut)
def create_job(
    body: JobCreate,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> JobDetailOut:
    rate_limit.check(pid)
    try:
        normalized = llm.normalize_ad(db, pid, body.raw_text)
    except llm.LLMError as e:
        raise HTTPException(status_code=502, detail=f"LLM normalize failed: {e}") from e

    job = Job(
        profile_id=pid,
        title=str(normalized.get("title", ""))[:300],
        company=str(normalized.get("company", ""))[:200],
        location=str(normalized.get("location", ""))[:200],
        source_url=body.source_url,
        raw_text=body.raw_text,
        normalized_json=normalized,
        comp_min=normalized.get("comp_min"),
        comp_max=normalized.get("comp_max"),
        currency=(normalized.get("currency") or None),
        status="to_assess",
    )
    db.add(job)
    db.flush()
    db.add(JobEvent(job_id=job.id, event_type="created", payload_json={"source": "manual"}))
    db.commit()
    db.refresh(job)
    return JobDetailOut.from_model(job)


@router.get("/{job_id}", response_model=JobDetailOut)
def get_job(
    job_id: UUID,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> JobDetailOut:
    j = db.get(Job, job_id)
    if not j or j.profile_id != pid:
        raise HTTPException(status_code=404, detail="Not found")
    return JobDetailOut.from_model(j)


@router.patch("/{job_id}/status", response_model=JobOut)
def update_status(
    job_id: UUID,
    body: StatusUpdate,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> JobOut:
    if body.status not in VALID_STATUS:
        raise HTTPException(status_code=400, detail=f"Invalid status '{body.status}'")
    j = db.get(Job, job_id)
    if not j or j.profile_id != pid:
        raise HTTPException(status_code=404, detail="Not found")
    prev = j.status
    j.status = body.status
    now = datetime.utcnow()
    if body.status == "applied" and j.applied_at is None:
        j.applied_at = now
    if body.status == "rejected":
        j.rejected_at = now
    db.add(JobEvent(
        job_id=j.id,
        event_type="status_change",
        payload_json={"from": prev, "to": body.status, "note": body.note},
    ))
    db.commit()
    db.refresh(j)
    return JobOut.from_model(j)


@router.patch("/{job_id}", response_model=JobDetailOut)
def update_job(
    job_id: UUID,
    body: JobUpdate,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> JobDetailOut:
    j = db.get(Job, job_id)
    if not j or j.profile_id != pid:
        raise HTTPException(status_code=404, detail="Not found")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(j, k, v)
    db.commit()
    db.refresh(j)
    return JobDetailOut.from_model(j)


@router.delete("/{job_id}")
def delete_job(
    job_id: UUID,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> dict:
    j = db.get(Job, job_id)
    if not j or j.profile_id != pid:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(j)
    db.commit()
    return {"ok": True}
