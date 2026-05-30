"""CRUD for structured background entities: Education and Credentials.

Mirrors the role CRUD in career_base.py: account-scoped, 404 on cross-account
access, Pydantic In/Out schemas. Credentials cover both certifications and
courses via `kind`. These feed the CV pipeline through _strategy_context.
"""
from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_account_id
from app.db import get_db
from app.models.background import Credential, Education

router = APIRouter(prefix="/background", tags=["background"])


# ── Education ────────────────────────────────────────────────────────────────
class EducationIn(BaseModel):
    institution: str = Field(min_length=1, max_length=200)
    degree: str | None = Field(default=None, max_length=200)
    field_of_study: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    location: str | None = Field(default=None, max_length=200)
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
