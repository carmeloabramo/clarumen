from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import LLMError
from app.agents import enrich as enrich_agent
from app.agents import linkedin as linkedin_agent
from app.api.deps import current_account_id, require_active_subscription
from app.db import get_db
from app.models.achievement import Achievement
from app.models.career_role import CareerRole
from app.models.strategy import AchievementDoc, LinkedInDoc, MasterCV, PositioningDoc
from app.services import rate_limit
from app.services.career_render import sync_achievement_doc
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


# ── Structured achievements (Phase 1.7 / Phase C) ────────────────────────────


class AchievementIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    context: str | None = Field(default=None, max_length=2000)
    metric: str | None = Field(default=None, max_length=600)
    # Cap matches the frontend `slice(0, 12)` in AchievementEditModal. The
    # prompt asks for ≤6; 12 is a generous server-side guardrail against a
    # crafted PUT that bypasses the UI.
    skills: list[str] = Field(default_factory=list, max_length=12)
    role_id: UUID | None = None


class AchievementOut(BaseModel):
    id: UUID
    title: str
    context: str | None
    metric: str | None
    skills: list[str]
    role_id: UUID | None

    model_config = {"from_attributes": True}


class AchievementExtractResult(BaseModel):
    created: int
    skipped: int


def _verify_role_belongs_to_account(db: Session, role_id: UUID | None, account_id: UUID) -> None:
    """If role_id is set, confirm the role exists and belongs to the account.
    Prevents a malicious or buggy client from linking an achievement to
    another account's role."""
    if role_id is None:
        return
    role = db.get(CareerRole, role_id)
    if not role or role.account_id != account_id:
        raise HTTPException(status_code=422, detail="role_id does not belong to this account")


@router.get("/achievements/items", response_model=list[AchievementOut])
def list_achievements(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> list[AchievementOut]:
    rows = (
        db.execute(
            select(Achievement)
            .where(Achievement.account_id == aid)
            .order_by(Achievement.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [AchievementOut.model_validate(r) for r in rows]


@router.post("/achievements/items", response_model=AchievementOut, status_code=201)
def create_achievement(
    body: AchievementIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AchievementOut:
    _verify_role_belongs_to_account(db, body.role_id, aid)
    item = Achievement(
        id=uuid4(),
        account_id=aid,
        role_id=body.role_id,
        title=body.title,
        context=body.context,
        metric=body.metric,
        skills=body.skills,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    # Snapshot the response BEFORE sync_achievement_doc commits a second
    # time. expire_on_commit=True would otherwise lazy-reload via SELECT.
    out = AchievementOut.model_validate(item)
    sync_achievement_doc(db, aid)
    return out


@router.put("/achievements/items/{item_id}", response_model=AchievementOut)
def update_achievement(
    item_id: UUID,
    body: AchievementIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AchievementOut:
    _verify_role_belongs_to_account(db, body.role_id, aid)
    item = db.get(Achievement, item_id)
    if not item or item.account_id != aid:
        raise HTTPException(status_code=404, detail="Achievement not found")
    item.title = body.title
    item.context = body.context
    item.metric = body.metric
    item.skills = body.skills
    item.role_id = body.role_id
    db.commit()
    db.refresh(item)
    out = AchievementOut.model_validate(item)  # snapshot before sync's second commit
    sync_achievement_doc(db, aid)
    return out


@router.delete("/achievements/items/{item_id}", status_code=204)
def delete_achievement(
    item_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> None:
    item = db.get(Achievement, item_id)
    if not item or item.account_id != aid:
        raise HTTPException(status_code=404, detail="Achievement not found")
    db.delete(item)
    db.commit()
    sync_achievement_doc(db, aid)


@router.post(
    "/achievements/items/extract-from-markdown",
    response_model=AchievementExtractResult,
)
def extract_achievements_from_markdown(
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_active_subscription),
    db: Session = Depends(get_db),
) -> AchievementExtractResult:
    """One-time migration: convert the legacy free-text achievement_docs.content_md
    into structured Achievement rows. Mirrors the career_roles extract pattern.
    Refuses (409) if any structured rows already exist for the account.
    """
    rate_limit.check(aid)
    existing = db.execute(
        select(Achievement.id).where(Achievement.account_id == aid).limit(1)
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=409,
            detail="achievements is not empty; refusing to extract",
        )

    doc = db.execute(
        select(AchievementDoc).where(AchievementDoc.account_id == aid)
    ).scalar_one_or_none()
    source_md = (doc.content_md if doc else "").strip()
    if not source_md:
        return AchievementExtractResult(created=0, skipped=0)

    try:
        raw_items = enrich_agent.extract_achievements_from_md(db, aid, source_md)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))

    created = 0
    skipped = 0
    for entry in raw_items:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        # Force role_id None on extract — the LLM doesn't see CareerRole IDs.
        # The user can wire achievements to roles via the picker afterwards.
        entry["role_id"] = None
        try:
            parsed = AchievementIn(**entry)
        except ValidationError:
            skipped += 1
            continue
        db.add(
            Achievement(
                id=uuid4(),
                account_id=aid,
                role_id=None,
                title=parsed.title,
                context=parsed.context,
                metric=parsed.metric,
                skills=parsed.skills,
            )
        )
        created += 1

    db.commit()
    sync_achievement_doc(db, aid)
    return AchievementExtractResult(created=created, skipped=skipped)

