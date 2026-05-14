import io
from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import LLMError
from app.agents import enrich as enrich_agent
from app.api.deps import current_profile_id, require_active_subscription
from app.db import get_db
from app.models.career_role import CareerRole
from app.models.strategy import CareerBaseDoc
from app.services import rate_limit
from app.services.career_render import sync_career_base_doc

router = APIRouter(prefix="/career-base", tags=["career-base"])


class CareerBaseOut(BaseModel):
    content_md: str


class CareerBaseUpdate(BaseModel):
    content_md: str


class RawTextIn(BaseModel):
    raw_text: str = Field(min_length=10)


class MessageIn(BaseModel):
    role: str
    content: str


class EnrichTurnIn(BaseModel):
    career_base_md: str
    messages: list[MessageIn]


class EnrichApplyIn(BaseModel):
    career_base_md: str
    messages: list[MessageIn]


EmploymentType = Literal["full-time", "part-time", "contract", "freelance", "internship"]


class AchievementItem(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    metric: str | None = Field(default=None, max_length=300)
    skills: list[str] = Field(default_factory=list)


class RoleIn(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    start_date: date
    end_date: date | None = None
    location: str | None = Field(default=None, max_length=200)
    employment_type: EmploymentType | None = None
    summary: str | None = Field(default=None, max_length=4000)
    achievements: list[AchievementItem] = Field(default_factory=list)


class RoleOut(BaseModel):
    id: UUID
    company: str
    title: str
    start_date: date
    end_date: date | None
    location: str | None
    employment_type: str | None
    summary: str | None
    achievements: list[dict]

    model_config = {"from_attributes": True}


class ExtractResult(BaseModel):
    created: int
    skipped: int


def _get_or_create(db: Session, pid: UUID) -> CareerBaseDoc:
    row = db.execute(select(CareerBaseDoc).where(CareerBaseDoc.profile_id == pid)).scalar_one_or_none()
    if not row:
        row = CareerBaseDoc(profile_id=pid, content_md="")
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.get("", response_model=CareerBaseOut)
def get_career_base(
    pid: UUID = Depends(current_profile_id), db: Session = Depends(get_db)
) -> CareerBaseOut:
    row = _get_or_create(db, pid)
    return CareerBaseOut(content_md=row.content_md)


@router.put("", response_model=CareerBaseOut)
def update_career_base(
    body: CareerBaseUpdate,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> CareerBaseOut:
    row = _get_or_create(db, pid)
    row.content_md = body.content_md
    db.commit()
    return CareerBaseOut(content_md=row.content_md)


def _extract_text_from_file(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        try:
            import pdfplumber
        except ImportError as e:
            raise HTTPException(status_code=500, detail="PDF support not installed") from e
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = [page.extract_text() or "" for page in pdf.pages]
        text = "\n".join(pages).strip()
        if not text:
            raise HTTPException(status_code=422, detail="Could not extract text from PDF — try copy/paste instead")
        return text
    if name.endswith(".docx"):
        try:
            from docx import Document
        except ImportError as e:
            raise HTTPException(status_code=500, detail="DOCX support not installed") from e
        doc = Document(io.BytesIO(data))
        text = "\n".join(p.text for p in doc.paragraphs if p.text.strip()).strip()
        if not text:
            raise HTTPException(status_code=422, detail="Could not extract text from DOCX — try copy/paste instead")
        return text
    raise HTTPException(status_code=415, detail="Unsupported file type — upload PDF or DOCX")


@router.post("/import/file", response_model=CareerBaseOut)
async def import_from_file(
    file: UploadFile = File(...),
    pid: UUID = Depends(current_profile_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CareerBaseOut:
    rate_limit.check(pid)
    data = await file.read()
    raw_text = _extract_text_from_file(file.filename or "", data)
    try:
        content_md = enrich_agent.clean_career_base(db, pid, raw_text)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return CareerBaseOut(content_md=content_md)


@router.post("/import/text", response_model=CareerBaseOut)
def import_from_text(
    body: RawTextIn,
    pid: UUID = Depends(current_profile_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CareerBaseOut:
    rate_limit.check(pid)
    try:
        content_md = enrich_agent.clean_career_base(db, pid, body.raw_text)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return CareerBaseOut(content_md=content_md)


@router.post("/enrich/turn")
def enrich_turn(
    body: EnrichTurnIn,
    pid: UUID = Depends(current_profile_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> dict:
    messages = [m.model_dump() for m in body.messages]
    try:
        reply = enrich_agent.enrich_turn(db, pid, body.career_base_md, messages)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return {"content": reply}


@router.post("/enrich/apply", response_model=CareerBaseOut)
def enrich_apply(
    body: EnrichApplyIn,
    pid: UUID = Depends(current_profile_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> CareerBaseOut:
    rate_limit.check(pid)
    messages = [m.model_dump() for m in body.messages]
    try:
        content_md = enrich_agent.enrich_apply(db, pid, body.career_base_md, messages)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return CareerBaseOut(content_md=content_md)


def _list_roles(db: Session, pid: UUID) -> list[CareerRole]:
    return (
        db.execute(
            select(CareerRole)
            .where(CareerRole.profile_id == pid)
            .order_by(
                CareerRole.start_date.desc(),
                CareerRole.end_date.is_(None).desc(),
                CareerRole.end_date.desc(),
            )
        )
        .scalars()
        .all()
    )


def _to_out(role: CareerRole) -> RoleOut:
    return RoleOut(
        id=role.id,
        company=role.company,
        title=role.title,
        start_date=role.start_date,
        end_date=role.end_date,
        location=role.location,
        employment_type=role.employment_type,
        summary=role.summary,
        achievements=role.achievements or [],
    )


@router.get("/roles", response_model=list[RoleOut])
def list_roles(
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> list[RoleOut]:
    return [_to_out(r) for r in _list_roles(db, pid)]


@router.post("/roles", response_model=RoleOut, status_code=201)
def create_role(
    body: RoleIn,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> RoleOut:
    if body.end_date and body.end_date < body.start_date:
        raise HTTPException(status_code=422, detail="end_date cannot precede start_date")
    role = CareerRole(
        id=uuid4(),
        profile_id=pid,
        company=body.company,
        title=body.title,
        start_date=body.start_date,
        end_date=body.end_date,
        location=body.location,
        employment_type=body.employment_type,
        summary=body.summary,
        achievements=[a.model_dump() for a in body.achievements],
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    sync_career_base_doc(db, pid)
    return _to_out(role)


@router.put("/roles/{role_id}", response_model=RoleOut)
def update_role(
    role_id: UUID,
    body: RoleIn,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> RoleOut:
    if body.end_date and body.end_date < body.start_date:
        raise HTTPException(status_code=422, detail="end_date cannot precede start_date")
    role = db.get(CareerRole, role_id)
    if not role or role.profile_id != pid:
        raise HTTPException(status_code=404, detail="Role not found")
    role.company = body.company
    role.title = body.title
    role.start_date = body.start_date
    role.end_date = body.end_date
    role.location = body.location
    role.employment_type = body.employment_type
    role.summary = body.summary
    role.achievements = [a.model_dump() for a in body.achievements]
    db.commit()
    db.refresh(role)
    sync_career_base_doc(db, pid)
    return _to_out(role)


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(
    role_id: UUID,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> None:
    role = db.get(CareerRole, role_id)
    if not role or role.profile_id != pid:
        raise HTTPException(status_code=404, detail="Role not found")
    db.delete(role)
    db.commit()
    sync_career_base_doc(db, pid)


@router.post("/roles/extract-from-markdown", response_model=ExtractResult)
def extract_roles_from_markdown(
    pid: UUID = Depends(current_profile_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> ExtractResult:
    """One-time migration: convert the user's existing free-text content_md
    into structured CareerRole rows. Safe to call multiple times — only
    inserts when career_roles is empty for this profile (so a re-run after a
    partial failure starts from a clean slate).
    """
    rate_limit.check(pid)
    existing = _list_roles(db, pid)
    if existing:
        raise HTTPException(status_code=409, detail="career_roles is not empty; refusing to extract")

    doc = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.profile_id == pid)
    ).scalar_one_or_none()
    source_md = (doc.content_md if doc else "").strip()
    if not source_md:
        return ExtractResult(created=0, skipped=0)

    try:
        raw_roles = enrich_agent.extract_roles_from_md(db, pid, source_md)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))

    created = 0
    skipped = 0
    for entry in raw_roles:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        try:
            parsed = RoleIn(**entry)
        except ValidationError:
            skipped += 1
            continue
        if parsed.end_date and parsed.end_date < parsed.start_date:
            skipped += 1
            continue
        db.add(
            CareerRole(
                id=uuid4(),
                profile_id=pid,
                company=parsed.company,
                title=parsed.title,
                start_date=parsed.start_date,
                end_date=parsed.end_date,
                location=parsed.location,
                employment_type=parsed.employment_type,
                summary=parsed.summary,
                achievements=[a.model_dump() for a in parsed.achievements],
            )
        )
        created += 1

    db.commit()
    sync_career_base_doc(db, pid)
    return ExtractResult(created=created, skipped=skipped)
