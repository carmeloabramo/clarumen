"""Account-level routes — `/accounts/me/*`.

Replaces the former `/profiles/*` surface from Phase 1.8's profile collapse.
Every route operates on the current authenticated account.
"""
import json
import re
import shutil
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_account_id
from app.db import get_db
from app.models.account import Account
from app.models.coach_session import CoachSession
from app.models.job import Job
from app.models.strategy import (
    AchievementDoc,
    CareerBaseDoc,
    LinkedInDoc,
    MasterCV,
    PersonalityResult,
    PositioningDoc,
)
from app.services import rate_limit
from app.services.pdf import PDF_DIR
from app.services.seed import (
    CV_SLOTS,
    DEFAULT_ACHIEVEMENTS,
    DEFAULT_CV_TITLES,
    DEFAULT_POSITIONING,
)
from app.services.session import COOKIE_NAME


def _json_serial(obj: object) -> object:
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Not JSON serializable: {type(obj)}")


def seed_account_defaults(db: Session, account_id: UUID) -> None:
    """Seed the strategy library for a freshly-created account: 3 master CV
    slots, achievement doc, positioning doc, LinkedIn doc, career base doc.
    Idempotent — checks for existing rows first."""
    existing = db.execute(
        select(MasterCV.id).where(MasterCV.account_id == account_id).limit(1)
    ).scalar_one_or_none()
    if existing:
        return
    for slot in CV_SLOTS:
        db.add(
            MasterCV(
                account_id=account_id,
                variant=slot,
                title=DEFAULT_CV_TITLES[slot],
                content_md="",
            )
        )
    db.add(CareerBaseDoc(account_id=account_id, content_md=""))
    db.add(AchievementDoc(account_id=account_id, content_md=DEFAULT_ACHIEVEMENTS))
    db.add(PositioningDoc(account_id=account_id, content_md=DEFAULT_POSITIONING))
    db.add(LinkedInDoc(account_id=account_id, content_md=""))
    db.commit()


router = APIRouter(prefix="/accounts", tags=["accounts"])


class AccountMeOut(BaseModel):
    id: UUID
    email: str
    name: str
    avatar: str
    is_admin: bool
    subscription_status: str
    intent_path: str
    interface_language: str
    cv_language: str

    @classmethod
    def from_model(cls, a: Account) -> "AccountMeOut":
        return cls(
            id=a.id,
            email=a.email,
            name=a.name or "",
            avatar=a.avatar or "",
            is_admin=a.is_admin,
            subscription_status=a.subscription_status,
            intent_path=a.intent_path or "",
            interface_language=a.interface_language,
            cv_language=a.cv_language,
        )


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    avatar: str | None = Field(default=None, max_length=8)


@router.get("/me", response_model=AccountMeOut)
def get_me(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> AccountMeOut:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    return AccountMeOut.from_model(a)


@router.patch("/me", response_model=AccountMeOut)
def update_me(
    body: AccountUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AccountMeOut:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    if body.name is not None:
        a.name = body.name
    if body.avatar is not None:
        a.avatar = body.avatar
    db.commit()
    db.refresh(a)
    return AccountMeOut.from_model(a)


@router.get("/me/home-summary")
def get_home_summary(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> dict:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")

    career_base = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.account_id == aid)
    ).scalar_one_or_none()
    cvs = db.execute(select(MasterCV).where(MasterCV.account_id == aid)).scalars().all()
    achievements = db.execute(
        select(AchievementDoc).where(AchievementDoc.account_id == aid)
    ).scalar_one_or_none()
    positioning = db.execute(
        select(PositioningDoc).where(PositioningDoc.account_id == aid)
    ).scalar_one_or_none()
    jobs = (
        db.execute(select(Job).where(Job.account_id == aid).order_by(Job.created_at.desc()))
        .scalars()
        .all()
    )

    open_session = db.execute(
        select(CoachSession)
        .where(CoachSession.account_id == aid, CoachSession.status == "open")
        .order_by(CoachSession.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    career_base_filled = bool(career_base and career_base.content_md.strip())
    cvs_with_content = sum(1 for c in cvs if c.content_md.strip())

    jobs_by_tier: dict[str, int] = {"a": 0, "b": 0, "c": 0}
    for j in jobs:
        tier = (j.tier or "").lower()
        if tier in jobs_by_tier:
            jobs_by_tier[tier] += 1

    recent_activity = [
        {
            "kind": "job",
            "label": f'{j.title or "Untitled role"} at {j.company or "Unknown"}',
            "ts": j.created_at.isoformat() if j.created_at else "",
            "href": f"/jobs/{j.id}",
        }
        for j in jobs[:5]
    ]

    return {
        "career_base_filled": career_base_filled,
        "strategy_counts": {
            "cvs": cvs_with_content,
            "achievements": 1 if (achievements and achievements.content_md.strip()) else 0,
            "positioning": 1 if (positioning and positioning.content_md.strip()) else 0,
        },
        "open_coach_session_id": str(open_session.id) if open_session else None,
        "jobs_by_tier": jobs_by_tier,
        "recent_activity": recent_activity,
    }


def _is_secure(request: Request) -> bool:
    fwd = request.headers.get("x-forwarded-proto", "").lower()
    if fwd:
        return fwd == "https"
    return request.url.scheme == "https"


class SeedFromCVBody(BaseModel):
    raw_cv_text: str = Field(min_length=50)


@router.post("/me/seed-from-cv")
def seed_from_cv(
    body: SeedFromCVBody,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    """Split a pasted CV into up to 3 master variants. Called from onboarding."""
    from app.agents import LLMError, cv_splitter
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    rate_limit.check(aid)
    try:
        variants = cv_splitter.split_cv_into_variants(db, aid, body.raw_cv_text)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=f"Split failed: {e}") from e

    filled: list[str] = []
    for slot, variant in zip(CV_SLOTS, variants, strict=False):
        row = db.execute(
            select(MasterCV).where(MasterCV.account_id == aid, MasterCV.variant == slot)
        ).scalar_one_or_none()
        if row:
            row.title = variant["title"] or row.title
            row.content_md = variant["content_md"]
        else:
            db.add(
                MasterCV(
                    account_id=aid,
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


@router.post("/me/classify-intent")
def classify_intent(
    body: ClassifyIntentBody,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    from app.agents import classifier
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    return classifier.classify_intent(db, aid, body.answer.strip())


class UpdateIntentBody(BaseModel):
    answer: str = Field(min_length=1, max_length=2000)
    path: str = Field(pattern="^(optimizer|searcher)$")


@router.patch("/me/intent", response_model=AccountMeOut)
def update_intent(
    body: UpdateIntentBody,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AccountMeOut:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    a.intent_answer = body.answer.strip()
    a.intent_path = body.path
    db.commit()
    db.refresh(a)
    return AccountMeOut.from_model(a)


@router.get("/me/export")
def export_account(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Response:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")

    career_base = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.account_id == aid)
    ).scalar_one_or_none()
    cvs = (
        db.execute(select(MasterCV).where(MasterCV.account_id == aid).order_by(MasterCV.variant))
        .scalars()
        .all()
    )
    achievements = db.execute(
        select(AchievementDoc).where(AchievementDoc.account_id == aid)
    ).scalar_one_or_none()
    positioning = db.execute(
        select(PositioningDoc).where(PositioningDoc.account_id == aid)
    ).scalar_one_or_none()
    linkedin = db.execute(
        select(LinkedInDoc).where(LinkedInDoc.account_id == aid)
    ).scalar_one_or_none()
    personality = (
        db.execute(select(PersonalityResult).where(PersonalityResult.account_id == aid))
        .scalars()
        .all()
    )
    jobs = (
        db.execute(select(Job).where(Job.account_id == aid).order_by(Job.created_at))
        .scalars()
        .all()
    )

    data = {
        "schema_version": 2,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "note": (
            "Tailored CV PDFs are derived artefacts and not included; the markdown source "
            "is preserved in each job entry."
        ),
        "account": {
            "id": a.id, "email": a.email, "name": a.name, "avatar": a.avatar,
            "intent_answer": a.intent_answer, "intent_path": a.intent_path,
            "interface_language": a.interface_language, "cv_language": a.cv_language,
            "created_at": a.created_at,
        },
        "career_base": {"content_md": career_base.content_md if career_base else ""},
        "master_cvs": [
            {"variant": c.variant, "title": c.title, "content_md": c.content_md} for c in cvs
        ],
        "achievements": {"content_md": achievements.content_md if achievements else ""},
        "positioning": {"content_md": positioning.content_md if positioning else ""},
        "linkedin": {"content_md": linkedin.content_md if linkedin else ""},
        "personality_results": [
            {"test_kind": r.test_kind, "scores": r.scores, "taken_at": r.taken_at}
            for r in personality
        ],
        "jobs": [
            {
                "id": j.id, "title": j.title, "company": j.company, "location": j.location,
                "source_url": j.source_url, "status": j.status,
                "comp_min": j.comp_min, "comp_max": j.comp_max, "currency": j.currency,
                "energy_rating": j.energy_rating, "fit_score": j.fit_score, "tier": j.tier,
                "cv_variant_used": j.cv_variant_used, "raw_text": j.raw_text,
                "normalized_json": j.normalized_json, "assessment_json": j.assessment_json,
                "assessment_md": j.assessment_md, "tailored_cv_md": j.tailored_cv_md,
                "interview_prep_md": j.interview_prep_md, "notes": j.notes,
                "created_at": j.created_at, "applied_at": j.applied_at,
            }
            for j in jobs
        ],
    }

    content = json.dumps(data, default=_json_serial, indent=2, ensure_ascii=False)
    slug = re.sub(r"[^\w\-]", "_", (a.name or a.email.split("@")[0]).lower())
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    filename = f"clarumen-export-{slug}-{date_str}.json"
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class DeleteAccountBody(BaseModel):
    confirm_email: str = Field(min_length=1, max_length=320)


@router.delete("/me", status_code=204)
def delete_account(
    body: DeleteAccountBody,
    request: Request,
    response: Response,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> None:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    if body.confirm_email.strip().lower() != a.email.lower():
        raise HTTPException(status_code=400, detail="Confirmation email does not match")

    db.delete(a)
    db.commit()

    shutil.rmtree(PDF_DIR / str(aid), ignore_errors=True)
    response.delete_cookie(key=COOKIE_NAME, httponly=True, secure=_is_secure(request), samesite="lax")
