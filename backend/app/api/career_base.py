import io
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_profile_id
from app.db import get_db
from app.models.strategy import CareerBaseDoc
from app.services import llm, rate_limit
from app.services.llm import LLMError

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
    db: Session = Depends(get_db),
) -> CareerBaseOut:
    rate_limit.check(pid)
    data = await file.read()
    raw_text = _extract_text_from_file(file.filename or "", data)
    ctx = llm._context(db, pid)
    try:
        content_md = llm.clean_career_base(ctx, raw_text)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return CareerBaseOut(content_md=content_md)


@router.post("/import/text", response_model=CareerBaseOut)
def import_from_text(
    body: RawTextIn,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> CareerBaseOut:
    rate_limit.check(pid)
    ctx = llm._context(db, pid)
    try:
        content_md = llm.clean_career_base(ctx, body.raw_text)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return CareerBaseOut(content_md=content_md)


@router.post("/enrich/turn")
def enrich_turn(
    body: EnrichTurnIn,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> dict:
    ctx = llm._context(db, pid)
    messages = [m.model_dump() for m in body.messages]
    try:
        reply = llm.enrich_turn(ctx, body.career_base_md, messages)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return {"content": reply}


@router.post("/enrich/apply", response_model=CareerBaseOut)
def enrich_apply(
    body: EnrichApplyIn,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> CareerBaseOut:
    rate_limit.check(pid)
    ctx = llm._context(db, pid)
    messages = [m.model_dump() for m in body.messages]
    try:
        content_md = llm.enrich_apply(ctx, body.career_base_md, messages)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return CareerBaseOut(content_md=content_md)
