"""CRUD for structured background entities: Education and Credentials.

Mirrors the role CRUD in career_base.py: account-scoped, 404 on cross-account
access, Pydantic In/Out schemas. Credentials cover both certifications and
courses via `kind`. These feed the CV pipeline through _strategy_context.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import LLM_USER_FACING_ERROR, LLMError
from app.agents import enrich as enrich_agent
from app.api.deps import current_account_id, require_active_subscription
from app.db import get_db
from app.models.account import Account, compose_full_name, split_full_name
from app.models.background import (
    Credential,
    Education,
    Interest,
    Patent,
    Publication,
    Volunteering,
)
from app.models.strategy import CareerBaseDoc
from app.services import rate_limit

log = logging.getLogger(__name__)

router = APIRouter(prefix="/background", tags=["background"])


# ── Education ────────────────────────────────────────────────────────────────
class EducationIn(BaseModel):
    institution: str = Field(min_length=1, max_length=200)
    degree: str | None = Field(default=None, max_length=200)
    field_of_study: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    location: str | None = Field(default=None, max_length=200)
    grade: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=4000)


class EducationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    institution: str
    degree: str | None
    field_of_study: str | None
    start_date: date | None
    end_date: date | None
    location: str | None
    grade: str | None
    notes: str | None


# ── Credentials (certification | course) ─────────────────────────────────────
CredentialKind = Literal["certification", "course"]


class CredentialIn(BaseModel):
    kind: CredentialKind
    name: str = Field(min_length=1, max_length=200)
    issuer: str | None = Field(default=None, max_length=200)
    issue_date: date | None = None
    expiry_date: date | None = None
    credential_id: str | None = Field(default=None, max_length=200)
    url: str | None = Field(default=None, max_length=300)

    @field_validator("url")
    @classmethod
    def _validate_url(cls, v: str | None) -> str | None:
        if v is None:
            return v
        s = v.strip()
        if not s:
            return s
        if " " in s or "." not in s:
            raise ValueError("must be a valid URL or domain")
        return s


class CredentialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    kind: str
    name: str
    issuer: str | None
    issue_date: date | None
    expiry_date: date | None
    credential_id: str | None
    url: str | None


def _check_date_order(start: date | None, end: date | None) -> None:
    if start and end and end < start:
        raise HTTPException(status_code=422, detail="end date cannot precede start date")


# ── Education endpoints ──────────────────────────────────────────────────────
@router.get("/education", response_model=list[EducationOut])
def list_education(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> list[Education]:
    return list(
        db.execute(
            select(Education)
            .where(Education.account_id == aid)
            .order_by(Education.end_date.is_(None).desc(), Education.end_date.desc())
        )
        .scalars()
        .all()
    )


@router.post("/education", response_model=EducationOut, status_code=201)
def create_education(
    body: EducationIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Education:
    _check_date_order(body.start_date, body.end_date)
    row = Education(id=uuid4(), account_id=aid, **body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/education/{education_id}", response_model=EducationOut)
def update_education(
    education_id: UUID,
    body: EducationIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Education:
    _check_date_order(body.start_date, body.end_date)
    row = db.get(Education, education_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Education entry not found")
    for field, value in body.model_dump().items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/education/{education_id}", status_code=204)
def delete_education(
    education_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(Education, education_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Education entry not found")
    db.delete(row)
    db.commit()


# ── Credential endpoints ─────────────────────────────────────────────────────
@router.get("/credentials", response_model=list[CredentialOut])
def list_credentials(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> list[Credential]:
    return list(
        db.execute(
            select(Credential)
            .where(Credential.account_id == aid)
            .order_by(Credential.issue_date.is_(None).desc(), Credential.issue_date.desc())
        )
        .scalars()
        .all()
    )


@router.post("/credentials", response_model=CredentialOut, status_code=201)
def create_credential(
    body: CredentialIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Credential:
    _check_date_order(body.issue_date, body.expiry_date)
    row = Credential(id=uuid4(), account_id=aid, **body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/credentials/{credential_id}", response_model=CredentialOut)
def update_credential(
    credential_id: UUID,
    body: CredentialIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Credential:
    _check_date_order(body.issue_date, body.expiry_date)
    row = db.get(Credential, credential_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Credential not found")
    for field, value in body.model_dump().items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/credentials/{credential_id}", status_code=204)
def delete_credential(
    credential_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(Credential, credential_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Credential not found")
    db.delete(row)
    db.commit()


# ── Volunteering (manual-only) ───────────────────────────────────────────────
class VolunteeringIn(BaseModel):
    organization: str = Field(min_length=1, max_length=200)
    role: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    location: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=4000)


class VolunteeringOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    organization: str
    role: str | None
    start_date: date | None
    end_date: date | None
    location: str | None
    description: str | None


@router.get("/volunteering", response_model=list[VolunteeringOut])
def list_volunteering(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> list[Volunteering]:
    return list(
        db.execute(
            select(Volunteering)
            .where(Volunteering.account_id == aid)
            .order_by(Volunteering.end_date.is_(None).desc(), Volunteering.end_date.desc())
        )
        .scalars()
        .all()
    )


@router.post("/volunteering", response_model=VolunteeringOut, status_code=201)
def create_volunteering(
    body: VolunteeringIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Volunteering:
    _check_date_order(body.start_date, body.end_date)
    row = Volunteering(id=uuid4(), account_id=aid, **body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/volunteering/{volunteering_id}", response_model=VolunteeringOut)
def update_volunteering(
    volunteering_id: UUID,
    body: VolunteeringIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Volunteering:
    _check_date_order(body.start_date, body.end_date)
    row = db.get(Volunteering, volunteering_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Volunteering entry not found")
    for field, value in body.model_dump().items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/volunteering/{volunteering_id}", status_code=204)
def delete_volunteering(
    volunteering_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(Volunteering, volunteering_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Volunteering entry not found")
    db.delete(row)
    db.commit()


# ── Publications (manual-only) ───────────────────────────────────────────────
class PublicationIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    authors: str | None = Field(default=None, max_length=500)
    venue: str | None = Field(default=None, max_length=300)
    year: int | None = Field(default=None, ge=1900, le=2100)
    url: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=4000)


class PublicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    authors: str | None
    venue: str | None
    year: int | None
    url: str | None
    notes: str | None


@router.get("/publications", response_model=list[PublicationOut])
def list_publications(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> list[Publication]:
    return list(
        db.execute(
            select(Publication)
            .where(Publication.account_id == aid)
            .order_by(Publication.year.is_(None).desc(), Publication.year.desc())
        )
        .scalars()
        .all()
    )


@router.post("/publications", response_model=PublicationOut, status_code=201)
def create_publication(
    body: PublicationIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Publication:
    row = Publication(id=uuid4(), account_id=aid, **body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/publications/{publication_id}", response_model=PublicationOut)
def update_publication(
    publication_id: UUID,
    body: PublicationIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Publication:
    row = db.get(Publication, publication_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Publication not found")
    for field, value in body.model_dump().items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/publications/{publication_id}", status_code=204)
def delete_publication(
    publication_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(Publication, publication_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Publication not found")
    db.delete(row)
    db.commit()


# ── Patents (manual-only) ────────────────────────────────────────────────────
PatentStatus = Literal["pending", "granted"]


class PatentIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    inventors: str | None = Field(default=None, max_length=500)
    patent_number: str | None = Field(default=None, max_length=100)
    status: PatentStatus = "pending"
    filing_date: date | None = None
    grant_date: date | None = None
    url: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=4000)


class PatentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    inventors: str | None
    patent_number: str | None
    status: str
    filing_date: date | None
    grant_date: date | None
    url: str | None
    notes: str | None


@router.get("/patents", response_model=list[PatentOut])
def list_patents(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> list[Patent]:
    return list(
        db.execute(
            select(Patent)
            .where(Patent.account_id == aid)
            .order_by(Patent.filing_date.is_(None).desc(), Patent.filing_date.desc())
        )
        .scalars()
        .all()
    )


@router.post("/patents", response_model=PatentOut, status_code=201)
def create_patent(
    body: PatentIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Patent:
    _check_date_order(body.filing_date, body.grant_date)
    row = Patent(id=uuid4(), account_id=aid, **body.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/patents/{patent_id}", response_model=PatentOut)
def update_patent(
    patent_id: UUID,
    body: PatentIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Patent:
    _check_date_order(body.filing_date, body.grant_date)
    row = db.get(Patent, patent_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Patent not found")
    for field, value in body.model_dump().items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/patents/{patent_id}", status_code=204)
def delete_patent(
    patent_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(Patent, patent_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Patent not found")
    db.delete(row)
    db.commit()


# ── Interests (one row per hobby / activity / sentence) ──────────────────────
# Soft cap inherited from the pre-0131 `accounts.interests TEXT[]` 30-tag limit
# (was enforced inline in the PATCH /accounts/me handler). The shape changed
# from array to table but the user-facing budget didn't — a CV's Interests
# section past ~30 entries stops being signal.
_MAX_INTERESTS_PER_ACCOUNT = 30


class InterestIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class InterestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    text: str


@router.get("/interests", response_model=list[InterestOut])
def list_interests(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> list[Interest]:
    return list(
        db.execute(
            select(Interest)
            .where(Interest.account_id == aid)
            .order_by(Interest.created_at)
        )
        .scalars()
        .all()
    )


@router.post("/interests", response_model=InterestOut, status_code=201)
def create_interest(
    body: InterestIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Interest:
    current = db.execute(
        select(func.count()).select_from(Interest).where(Interest.account_id == aid)
    ).scalar_one()
    if current >= _MAX_INTERESTS_PER_ACCOUNT:
        raise HTTPException(
            status_code=409,
            detail=f"Interests cap reached ({_MAX_INTERESTS_PER_ACCOUNT}); "
            "delete one to add another.",
        )
    row = Interest(id=uuid4(), account_id=aid, text=body.text.strip())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/interests/{interest_id}", response_model=InterestOut)
def update_interest(
    interest_id: UUID,
    body: InterestIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Interest:
    row = db.get(Interest, interest_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Interest not found")
    row.text = body.text.strip()
    db.commit()
    db.refresh(row)
    return row


@router.delete("/interests/{interest_id}", status_code=204)
def delete_interest(
    interest_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> None:
    row = db.get(Interest, interest_id)
    if not row or row.account_id != aid:
        raise HTTPException(status_code=404, detail="Interest not found")
    db.delete(row)
    db.commit()


# ── Extraction from the imported Career Base ─────────────────────────────────
def _persist_extracted_contact(db: Session, aid: UUID, contact: object) -> int:
    """Seed Account contact fields from extracted contact — SEED-ONLY per field:
    set a field only when it is currently empty/null (never overwrite a manual
    value). Email is never touched (it's the login identity). Returns the number
    of fields set. Adds to the session via the tracked Account row; caller commits."""
    if not isinstance(contact, dict) or not contact:
        return 0
    acct = db.get(Account, aid)
    if acct is None:
        return 0
    updated = 0
    name = (contact.get("name") or "").strip() if isinstance(contact.get("name"), str) else ""
    if name and not (acct.name or "").strip():
        # Seed-only: split the extracted full name into first/last (the source of
        # truth) and derive `name`. User can correct the parts on Career Base.
        first, last = split_full_name(name)
        acct.first_name = (first or "")[:60] or None
        acct.last_name = (last or "")[:60] or None
        acct.name = compose_full_name(acct.first_name, acct.last_name)
        updated += 1
    for attr, cap in (("phone", 40), ("location", 200), ("linkedin_url", 300), ("website", 300)):
        val = contact.get(attr)
        if not isinstance(val, str):
            continue
        val = val.strip()
        if not val or getattr(acct, attr):  # absent, or already set manually → skip
            continue
        if attr in ("linkedin_url", "website") and (" " in val or "." not in val):
            continue  # not URL-shaped — skip rather than store junk
        setattr(acct, attr, val[:cap])
        updated += 1
    return updated


def _has_rows(db: Session, model: type, aid: UUID) -> bool:
    return (
        db.execute(select(model.id).where(model.account_id == aid).limit(1)).first()
        is not None
    )


def _persist_extracted_education(db: Session, aid: UUID, rows: object) -> int:
    """Seed Education from extracted rows — SEED-ONLY: skips entirely if the
    account already has any education (manual entries are authoritative; never
    overwrite or duplicate). Adds to the session; caller commits. Invalid rows
    are skipped individually."""
    if not isinstance(rows, list) or not rows or _has_rows(db, Education, aid):
        return 0
    count = 0
    for item in rows:
        if not isinstance(item, dict):
            continue
        try:
            parsed = EducationIn(**item)
        except ValidationError:
            continue
        if parsed.start_date and parsed.end_date and parsed.end_date < parsed.start_date:
            continue
        db.add(Education(id=uuid4(), account_id=aid, **parsed.model_dump()))
        count += 1
    return count


def _persist_extracted_credentials(db: Session, aid: UUID, rows: object) -> int:
    """Seed Credentials (certifications/courses) — SEED-ONLY, same gate as
    education. Adds to the session; caller commits."""
    if not isinstance(rows, list) or not rows or _has_rows(db, Credential, aid):
        return 0
    count = 0
    for item in rows:
        if not isinstance(item, dict):
            continue
        try:
            parsed = CredentialIn(**item)
        except ValidationError:
            continue
        if parsed.issue_date and parsed.expiry_date and parsed.expiry_date < parsed.issue_date:
            continue
        db.add(Credential(id=uuid4(), account_id=aid, **parsed.model_dump()))
        count += 1
    return count


class BackgroundExtractResult(BaseModel):
    education_created: int = 0
    credentials_created: int = 0
    contact_updated: int = 0


@router.post("/extract-from-career-base", response_model=BackgroundExtractResult)
def extract_background_from_career_base(
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> BackgroundExtractResult:
    """Pull education + credentials from the stored Career Base text into the
    structured tables. For users who imported before extraction covered these
    (roles already present). Seed-only: no-op per table if it already has rows.
    Roles are untouched — this is the background-only counterpart to the role
    reformat endpoint."""
    rate_limit.check(aid)
    doc = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.account_id == aid)
    ).scalar_one_or_none()
    source_md = (doc.content_md if doc else "").strip()
    if not source_md:
        return BackgroundExtractResult()
    try:
        payload = enrich_agent.extract_career_base_from_md(db, aid, source_md)
    except LLMError as e:
        log.warning("background extract LLM failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e
    edu = _persist_extracted_education(db, aid, payload.get("education"))
    cred = _persist_extracted_credentials(db, aid, payload.get("credentials"))
    contact = _persist_extracted_contact(db, aid, payload.get("contact"))
    db.commit()
    return BackgroundExtractResult(
        education_created=edu, credentials_created=cred, contact_updated=contact
    )
