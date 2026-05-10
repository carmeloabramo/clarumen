from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_profile_id
from app.db import get_db
from app.models.profile import Profile
from app.models.strategy import AchievementDoc, CareerBaseDoc, LinkedInDoc, MasterCV, PositioningDoc, PromptTemplate
from app.services import llm, rate_limit
from app.services.crypto import decrypt, encrypt
from app.services.seed import (
    CV_SLOTS,
    DEFAULT_ACHIEVEMENTS,
    DEFAULT_CV_TITLES,
    DEFAULT_POSITIONING,
    DEFAULT_PROMPTS,
)
from app.services.session import COOKIE_NAME, encode

router = APIRouter(prefix="/profiles", tags=["profiles"])


class ProfileOut(BaseModel):
    id: UUID
    name: str
    avatar: str
    has_api_key: bool
    llm_provider: str
    llm_model: str
    intent_path: str

    @classmethod
    def from_model(cls, p: Profile) -> "ProfileOut":
        return cls(
            id=p.id,
            name=p.name,
            avatar=p.avatar,
            has_api_key=bool(p.llm_api_key_encrypted),
            llm_provider=p.llm_provider or "anthropic",
            llm_model=p.llm_model or "claude-opus-4-7",
            intent_path=p.intent_path or "",
        )


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    avatar: str | None = Field(default=None, max_length=8)
    api_key: str | None = Field(default=None, max_length=300)
    llm_provider: str | None = Field(default=None, max_length=20)
    llm_model: str | None = Field(default=None, max_length=100)


class ProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    avatar: str = Field(default="", max_length=8)
    api_key: str = Field(default="", max_length=300)


class SelectProfileBody(BaseModel):
    profile_id: UUID


@router.get("/me", response_model=ProfileOut)
def get_current_profile(
    pid: UUID = Depends(current_profile_id), db: Session = Depends(get_db)
) -> ProfileOut:
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(status_code=404, detail="Profile not found")
    return ProfileOut.from_model(p)


@router.patch("/{profile_id}", response_model=ProfileOut)
def update_profile(
    profile_id: UUID, body: ProfileUpdate, db: Session = Depends(get_db)
) -> ProfileOut:
    p = db.get(Profile, profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Profile not found")
    if body.name is not None:
        conflict = db.execute(
            select(Profile).where(Profile.name == body.name, Profile.id != profile_id)
        ).scalar_one_or_none()
        if conflict:
            raise HTTPException(status_code=409, detail="Profile name already exists")
        p.name = body.name
    if body.avatar is not None:
        p.avatar = body.avatar
    if body.api_key is not None:
        p.llm_api_key_encrypted = encrypt(body.api_key) if body.api_key else None
    if body.llm_provider is not None:
        p.llm_provider = body.llm_provider
    if body.llm_model is not None:
        p.llm_model = body.llm_model
    db.commit()
    db.refresh(p)
    return ProfileOut.from_model(p)


@router.get("", response_model=list[ProfileOut])
def list_profiles(db: Session = Depends(get_db)) -> list[ProfileOut]:
    rows = db.execute(select(Profile).order_by(Profile.created_at)).scalars().all()
    return [ProfileOut.from_model(p) for p in rows]


@router.post("", response_model=ProfileOut, status_code=status.HTTP_201_CREATED)
def create_profile(body: ProfileCreate, db: Session = Depends(get_db)) -> ProfileOut:
    existing = db.execute(select(Profile).where(Profile.name == body.name)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Profile name already exists")
    p = Profile(
        name=body.name,
        avatar=body.avatar,
        llm_api_key_encrypted=encrypt(body.api_key) if body.api_key else None,
    )
    db.add(p)
    db.flush()

    for slot in CV_SLOTS:
        db.add(MasterCV(profile_id=p.id, variant=slot, title=DEFAULT_CV_TITLES[slot], content_md=""))
    db.add(CareerBaseDoc(profile_id=p.id, content_md=""))
    db.add(AchievementDoc(profile_id=p.id, content_md=DEFAULT_ACHIEVEMENTS))
    db.add(PositioningDoc(profile_id=p.id, content_md=DEFAULT_POSITIONING))
    db.add(LinkedInDoc(profile_id=p.id, content_md=""))
    for kind, content in DEFAULT_PROMPTS.items():
        db.add(PromptTemplate(profile_id=p.id, kind=kind, content=content))

    db.commit()
    db.refresh(p)
    return ProfileOut.from_model(p)


@router.post("/select")
def select_profile(
    body: SelectProfileBody, response: Response, db: Session = Depends(get_db)
) -> dict:
    p = db.get(Profile, body.profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Profile not found")
    response.set_cookie(
        key=COOKIE_NAME,
        value=encode(str(p.id)),
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )
    return {"ok": True, "profile_id": str(p.id)}


@router.post("/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


class SeedFromCVBody(BaseModel):
    raw_cv_text: str = Field(min_length=50)


@router.post("/{profile_id}/seed-from-cv")
def seed_from_cv(
    profile_id: UUID, body: SeedFromCVBody, db: Session = Depends(get_db)
) -> dict:
    """Split a pasted CV into up to 3 master variants. Called from the create-profile wizard.

    The LLM picks themes that fit the candidate; the result fills slots slot_1, slot_2, slot_3
    in order. Slots that the LLM didn't produce are left empty.
    """
    p = db.get(Profile, profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Profile not found")
    if not p.llm_api_key_encrypted:
        raise HTTPException(status_code=400, detail="Profile has no API key configured")
    rate_limit.check(profile_id)
    try:
        variants = llm.split_cv_into_variants(db, profile_id, body.raw_cv_text)
    except llm.LLMError as e:
        raise HTTPException(status_code=502, detail=f"Split failed: {e}") from e

    filled: list[str] = []
    for slot, variant in zip(CV_SLOTS, variants, strict=False):
        row = db.execute(
            select(MasterCV).where(MasterCV.profile_id == profile_id, MasterCV.variant == slot)
        ).scalar_one_or_none()
        if row:
            row.title = variant["title"] or row.title
            row.content_md = variant["content_md"]
        else:
            db.add(
                MasterCV(
                    profile_id=profile_id,
                    variant=slot,
                    title=variant["title"] or DEFAULT_CV_TITLES[slot],
                    content_md=variant["content_md"],
                )
            )
        filled.append(slot)
    db.commit()
    return {"ok": True, "filled_slots": filled}


class ClassifyIntentBody(BaseModel):
    answer: str = Field(min_length=1, max_length=2000)


@router.post("/{profile_id}/classify-intent")
def classify_intent(
    profile_id: UUID, body: ClassifyIntentBody, db: Session = Depends(get_db)
) -> dict:
    p = db.get(Profile, profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Profile not found")
    if not p.llm_api_key_encrypted:
        raise HTTPException(status_code=400, detail="Profile has no API key configured")
    ctx = llm.LLMContext(
        provider=p.llm_provider or "anthropic",
        model=p.llm_model or "claude-opus-4-7",
        api_key=decrypt(p.llm_api_key_encrypted),
    )
    return llm.classify_intent(ctx, body.answer.strip())


class UpdateIntentBody(BaseModel):
    answer: str = Field(min_length=1, max_length=2000)
    path: str = Field(pattern="^(optimizer|searcher)$")


@router.patch("/{profile_id}/intent", response_model=ProfileOut)
def update_intent(
    profile_id: UUID, body: UpdateIntentBody, db: Session = Depends(get_db)
) -> ProfileOut:
    p = db.get(Profile, profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Profile not found")
    p.intent_answer = body.answer.strip()
    p.intent_path = body.path
    db.commit()
    db.refresh(p)
    return ProfileOut.from_model(p)
