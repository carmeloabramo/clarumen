"""Seed-only persistence of extracted Career Base data (education,
credentials, contact).

Extracted verbatim from `app/api/background.py` (improvement report
P1-15, Batch 5): both the background router and `api/career_base.py`
call these from their extract endpoints, and the old arrangement made
career_base import private helpers from a sibling router. The
`EducationIn` / `CredentialIn` request schemas moved here with the
helpers — `_persist_extracted_education` / `_credentials` parse the
LLM payload through them, and a service must not import them back from
the router (layering + a real import cycle). `background.py` re-imports
them for its CRUD routes.

Commit contract: every helper only adds to / mutates the session — the
CALLER commits (both extract endpoints already do). Nothing here
flushes or commits.
"""
from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account, compose_full_name, split_full_name
from app.models.background import Credential, Education


class EducationIn(BaseModel):
    institution: str = Field(min_length=1, max_length=200)
    degree: str | None = Field(default=None, max_length=200)
    field_of_study: str | None = Field(default=None, max_length=200)
    start_date: date | None = None
    end_date: date | None = None
    location: str | None = Field(default=None, max_length=200)
    grade: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=4000)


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
