from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import LLMError
from app.agents import linkedin as linkedin_agent
from app.api.deps import current_account_id, require_active_subscription
from app.db import get_db
from app.models.strategy import AchievementDoc, LinkedInDoc, MasterCV, PositioningDoc
from app.services import rate_limit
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


class LinkedInOut(BaseModel):
    content_md: str


class TextUpdate(BaseModel):
    content_md: str


@router.get("/linkedin", response_model=LinkedInOut)
def get_linkedin(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> LinkedInOut:
    row = db.execute(select(LinkedInDoc).where(LinkedInDoc.account_id == aid)).scalar_one_or_none()
    return LinkedInOut(content_md=row.content_md if row else "")


@router.put("/linkedin", response_model=LinkedInOut)
def update_linkedin(
    body: TextUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> LinkedInOut:
    row = db.execute(select(LinkedInDoc).where(LinkedInDoc.account_id == aid)).scalar_one_or_none()
    if not row:
        row = LinkedInDoc(account_id=aid, content_md=body.content_md)
        db.add(row)
    else:
        row.content_md = body.content_md
    db.commit()
    return LinkedInOut(content_md=row.content_md)


@router.post("/linkedin/generate", response_model=LinkedInOut)
def generate_linkedin(
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> LinkedInOut:
    rate_limit.check(aid)
    try:
        content_md = linkedin_agent.generate_linkedin(db, aid)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    row = db.execute(select(LinkedInDoc).where(LinkedInDoc.account_id == aid)).scalar_one_or_none()
    if not row:
        row = LinkedInDoc(account_id=aid, content_md=content_md)
        db.add(row)
    else:
        row.content_md = content_md
    db.commit()
    return LinkedInOut(content_md=row.content_md)


@router.get("/master-cvs", response_model=list[MasterCVOut])
def list_master_cvs(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> list[MasterCVOut]:
    rows = (
        db.execute(select(MasterCV).where(MasterCV.account_id == aid).order_by(MasterCV.variant))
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
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> MasterCVOut:
    if slot not in CV_SLOTS:
        raise HTTPException(status_code=400, detail=f"Invalid slot, must be one of {CV_SLOTS}")
    row = db.execute(
        select(MasterCV).where(MasterCV.account_id == aid, MasterCV.variant == slot)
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
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> AchievementsOut:
    row = db.execute(
        select(AchievementDoc).where(AchievementDoc.account_id == aid)
    ).scalar_one_or_none()
    return AchievementsOut(content_md=row.content_md if row else "")


@router.put("/achievements", response_model=AchievementsOut)
def update_achievements(
    body: TextUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AchievementsOut:
    row = db.execute(
        select(AchievementDoc).where(AchievementDoc.account_id == aid)
    ).scalar_one_or_none()
    if not row:
        row = AchievementDoc(account_id=aid, content_md=body.content_md)
        db.add(row)
    else:
        row.content_md = body.content_md
    db.commit()
    return AchievementsOut(content_md=row.content_md)


@router.get("/positioning", response_model=PositioningOut)
def get_positioning(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> PositioningOut:
    row = db.execute(
        select(PositioningDoc).where(PositioningDoc.account_id == aid)
    ).scalar_one_or_none()
    return PositioningOut(content_md=row.content_md if row else "")


@router.put("/positioning", response_model=PositioningOut)
def update_positioning(
    body: TextUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> PositioningOut:
    row = db.execute(
        select(PositioningDoc).where(PositioningDoc.account_id == aid)
    ).scalar_one_or_none()
    if not row:
        row = PositioningDoc(account_id=aid, content_md=body.content_md)
        db.add(row)
    else:
        row.content_md = body.content_md
    db.commit()
    return PositioningOut(content_md=row.content_md)


