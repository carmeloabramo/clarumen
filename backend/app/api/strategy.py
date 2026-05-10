from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_profile_id
from app.db import get_db
from app.models.strategy import AchievementDoc, LinkedInDoc, MasterCV, PositioningDoc, PromptTemplate
from app.services import llm, rate_limit
from app.services.llm import LLMError
from app.services.seed import CV_SLOTS

router = APIRouter(prefix="/strategy", tags=["strategy"])


class MasterCVOut(BaseModel):
    id: UUID
    variant: str
    title: str
    content_md: str


class MasterCVUpdate(BaseModel):
    title: str | None = None
    content_md: str | None = None


class AchievementsOut(BaseModel):
    content_md: str


class PositioningOut(BaseModel):
    content_md: str


class PromptOut(BaseModel):
    kind: str
    content: str


class LinkedInOut(BaseModel):
    content_md: str


class TextUpdate(BaseModel):
    content_md: str


class PromptUpdate(BaseModel):
    content: str


@router.get("/linkedin", response_model=LinkedInOut)
def get_linkedin(
    pid: UUID = Depends(current_profile_id), db: Session = Depends(get_db)
) -> LinkedInOut:
    row = db.execute(select(LinkedInDoc).where(LinkedInDoc.profile_id == pid)).scalar_one_or_none()
    return LinkedInOut(content_md=row.content_md if row else "")


@router.put("/linkedin", response_model=LinkedInOut)
def update_linkedin(
    body: TextUpdate,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> LinkedInOut:
    row = db.execute(select(LinkedInDoc).where(LinkedInDoc.profile_id == pid)).scalar_one_or_none()
    if not row:
        row = LinkedInDoc(profile_id=pid, content_md=body.content_md)
        db.add(row)
    else:
        row.content_md = body.content_md
    db.commit()
    return LinkedInOut(content_md=row.content_md)


@router.post("/linkedin/generate", response_model=LinkedInOut)
def generate_linkedin(
    pid: UUID = Depends(current_profile_id), db: Session = Depends(get_db)
) -> LinkedInOut:
    rate_limit.check(pid)
    try:
        content_md = llm.generate_linkedin(db, pid)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    row = db.execute(select(LinkedInDoc).where(LinkedInDoc.profile_id == pid)).scalar_one_or_none()
    if not row:
        row = LinkedInDoc(profile_id=pid, content_md=content_md)
        db.add(row)
    else:
        row.content_md = content_md
    db.commit()
    return LinkedInOut(content_md=row.content_md)


@router.get("/master-cvs", response_model=list[MasterCVOut])
def list_master_cvs(
    pid: UUID = Depends(current_profile_id), db: Session = Depends(get_db)
) -> list[MasterCVOut]:
    rows = (
        db.execute(select(MasterCV).where(MasterCV.profile_id == pid).order_by(MasterCV.variant))
        .scalars()
        .all()
    )
    return [
        MasterCVOut(id=r.id, variant=r.variant, title=r.title, content_md=r.content_md)
        for r in rows
    ]


@router.put("/master-cvs/{slot}", response_model=MasterCVOut)
def update_master_cv(
    slot: str,
    body: MasterCVUpdate,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> MasterCVOut:
    if slot not in CV_SLOTS:
        raise HTTPException(status_code=400, detail=f"Invalid slot, must be one of {CV_SLOTS}")
    row = db.execute(
        select(MasterCV).where(MasterCV.profile_id == pid, MasterCV.variant == slot)
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Slot not found")
    if body.title is not None:
        row.title = body.title
    if body.content_md is not None:
        row.content_md = body.content_md
    db.commit()
    db.refresh(row)
    return MasterCVOut(id=row.id, variant=row.variant, title=row.title, content_md=row.content_md)


@router.get("/achievements", response_model=AchievementsOut)
def get_achievements(
    pid: UUID = Depends(current_profile_id), db: Session = Depends(get_db)
) -> AchievementsOut:
    row = db.execute(
        select(AchievementDoc).where(AchievementDoc.profile_id == pid)
    ).scalar_one_or_none()
    return AchievementsOut(content_md=row.content_md if row else "")


@router.put("/achievements", response_model=AchievementsOut)
def update_achievements(
    body: TextUpdate,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> AchievementsOut:
    row = db.execute(
        select(AchievementDoc).where(AchievementDoc.profile_id == pid)
    ).scalar_one_or_none()
    if not row:
        row = AchievementDoc(profile_id=pid, content_md=body.content_md)
        db.add(row)
    else:
        row.content_md = body.content_md
    db.commit()
    return AchievementsOut(content_md=row.content_md)


@router.get("/positioning", response_model=PositioningOut)
def get_positioning(
    pid: UUID = Depends(current_profile_id), db: Session = Depends(get_db)
) -> PositioningOut:
    row = db.execute(
        select(PositioningDoc).where(PositioningDoc.profile_id == pid)
    ).scalar_one_or_none()
    return PositioningOut(content_md=row.content_md if row else "")


@router.put("/positioning", response_model=PositioningOut)
def update_positioning(
    body: TextUpdate,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> PositioningOut:
    row = db.execute(
        select(PositioningDoc).where(PositioningDoc.profile_id == pid)
    ).scalar_one_or_none()
    if not row:
        row = PositioningDoc(profile_id=pid, content_md=body.content_md)
        db.add(row)
    else:
        row.content_md = body.content_md
    db.commit()
    return PositioningOut(content_md=row.content_md)


@router.get("/prompts", response_model=list[PromptOut])
def list_prompts(
    pid: UUID = Depends(current_profile_id), db: Session = Depends(get_db)
) -> list[PromptOut]:
    rows = (
        db.execute(
            select(PromptTemplate)
            .where(PromptTemplate.profile_id == pid)
            .order_by(PromptTemplate.kind)
        )
        .scalars()
        .all()
    )
    return [PromptOut(kind=r.kind, content=r.content) for r in rows]


@router.put("/prompts/{kind}", response_model=PromptOut)
def update_prompt(
    kind: str,
    body: PromptUpdate,
    pid: UUID = Depends(current_profile_id),
    db: Session = Depends(get_db),
) -> PromptOut:
    row = db.execute(
        select(PromptTemplate).where(
            PromptTemplate.profile_id == pid, PromptTemplate.kind == kind
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Prompt kind not found")
    row.content = body.content
    db.commit()
    return PromptOut(kind=row.kind, content=row.content)
