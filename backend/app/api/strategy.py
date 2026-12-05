import logging
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, StringConstraints, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.agents import LLM_USER_FACING_ERROR, BudgetExceeded, LLMError
from app.agents import career_brief as career_brief_agent
from app.agents import cv_composer as cv_composer_agent
from app.agents import enrich as enrich_agent
from app.agents import linkedin as linkedin_agent
from app.api.artifacts import serve_artifact
from app.api.deps import (
    PAID_TIERS,
    current_account,
    current_account_id,
    has_plan,
    require_good_standing,
    require_paid,
)
from app.db import get_db
from app.models.account import Account
from app.models.achievement import Achievement
from app.models.career_role import CareerRole
from app.models.coach_session import CoachSession
from app.models.linkedin_profile import LinkedInProfile
from app.models.strategy import (
    AchievementDoc,
    CareerBrief,
    LinkedInDoc,
    MasterCV,
    PersonalityResult,
    PositioningDoc,
)
from app.services import injection_filter, rate_limit
from app.services.career_render import sync_achievement_doc, sync_linkedin_doc
from app.services.pdf import PDF_MIME, PDFError, render_career_brief_pdf
from app.services.seed import CV_SLOTS
from app.services.storage import get_storage
from app.services.strategy_utils import (
    _account_deps_max_updated,
    _master_cv_is_stale,
    _validate_cv_configuration,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix="/strategy", tags=["strategy"])


class MasterCVOut(BaseModel):
    id: UUID
    variant: str
    title: str
    content_md: str
    # Phase E configuration fields. Frontend sends these on PUT; compose
    # endpoint reads them. Order in `role_ids` is the display order on the
    # composed CV. `achievement_ids_by_role` maps role UUID string ->
    # list of achievement UUID strings (JSON-friendly shape).
    role_ids: list[UUID] = Field(default_factory=list)
    achievement_ids_by_role: dict[str, list[str]] = Field(default_factory=dict)
    target_audience: str | None = None
    positioning_override: str | None = None
    # Derived staleness flag. True when content_md was composed before the
    # most recent change to a row this slot depends on (selected career
    # roles, selected achievements, the account's positioning doc). The
    # frontend renders a "Recompose" banner when true. Computed by the
    # list endpoint, not stored. Never-composed slots return False (no
    # banner, nothing to compare against).
    is_stale: bool = False
    # Audit Tier 3 #2: at most one row per account can be TRUE (enforced
    # via partial unique index in migration 0051). The LinkedIn agent
    # uses this slot's content_md as a distinguished framing block when
    # set; falls back to the all-slots context when no slot is primary.
    # Managed via dedicated POST set-/unset-linkedin-primary endpoints,
    # not via PUT — keeps the demote-siblings side effect out of the
    # generic update path.
    is_linkedin_primary: bool = False
    # When the slot's content was last composed (LLM compose or coach
    # save-to-library). NULL = never composed. Surfaced so the UI can show
    # provenance ("built by your coach on <date>") — the column existed
    # since Phase E but was never serialized (deep-review finding).
    composed_at: datetime | None = None
    # Provenance of the recompose configuration (migration 0138):
    # 'coach' | 'coach_fallback' | None (manual). Drives the coach-built
    # banner and the all-roles-fallback badge on the Strategy Library.
    # Literal-constrained (0138 review blocker): the frontend narrows to
    # this union in types.ts — an unexpected DB value must fail loudly at
    # serialization, not silently falsify the TS type.
    config_source: Literal["coach", "coach_fallback"] | None = None

    model_config = {"from_attributes": True}


class MasterCVUpdate(BaseModel):
    """Partial-update body for PUT /strategy/master-cvs/{slot}. Every field
    is optional — frontend sends only what changed. The content_md path
    stays open so the user can hand-tune the LLM-composed output without
    re-running the composer."""
    title: str | None = Field(default=None, max_length=200)
    # 50k-char cap on the markdown CV. A formatted CV in markdown sits well
    # under 10k for almost everyone; 50k is the safety ceiling for very long
    # academic CVs without leaving the field unbounded. Pre-launch P0 #11.
    content_md: str | None = Field(default=None, max_length=50_000)
    role_ids: list[UUID] | None = None
    achievement_ids_by_role: dict[str, list[str]] | None = None
    target_audience: str | None = Field(default=None, max_length=500)
    positioning_override: str | None = Field(default=None, max_length=4000)


class AchievementsOut(BaseModel):
    content_md: str


class PositioningOut(BaseModel):
    content_md: str


class LinkedInOut(BaseModel):
    content_md: str


class TextUpdate(BaseModel):
    # Generic text-document update — used by achievement doc, positioning
    # doc, and LinkedIn doc PUT endpoints. 30k cap is enough for the
    # longest prose document any user would maintain (positioning is
    # typically 3-4 paragraphs; achievement library is one entry per
    # role × paragraph each). Pre-launch P0 #11.
    content_md: str = Field(max_length=30_000)


# Legacy markdown endpoint — kept for the migration banner UX (the
# frontend reads it to know whether legacy content exists). PUT removed;
# direct markdown editing is replaced by the structured fields below.
@router.get("/linkedin", response_model=LinkedInOut)
def get_linkedin(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> LinkedInOut:
    row = db.execute(select(LinkedInDoc).where(LinkedInDoc.account_id == aid)).scalar_one_or_none()
    return LinkedInOut(content_md=row.content_md if row else "")


# ── Structured LinkedIn profile (Phase 1.7 / Phase D) ────────────────────────


class LinkedInProfileOut(BaseModel):
    headline: str
    about: str | None
    top_skills: list[str]
    featured_md: str | None
    # Default for the "mention what I'm looking for" toggle: off when the
    # user has a current role (the About is public). Not stored.
    looking_for_default: bool = True

    model_config = {"from_attributes": True}


class LinkedInGenerateIn(BaseModel):
    # None = use looking_for_default.
    include_looking_for: bool | None = None


def _linkedin_out(db: Session, aid: UUID, row: LinkedInProfile) -> LinkedInProfileOut:
    out = LinkedInProfileOut.model_validate(row)
    out.looking_for_default = linkedin_agent.looking_for_default(db, aid)
    return out


class LinkedInProfileIn(BaseModel):
    headline: str = Field(default="", max_length=220)
    about: str | None = Field(default=None, max_length=2600)
    # Cap at 20 items matches the agent generator's slice. The per-item
    # 100-char cap closes the gap from the Phase D postmortem: a crafted
    # PUT could otherwise send 10,000-char "skills". 100 chars covers any
    # legitimate compound skill tag ("cross-functional stakeholder
    # management at the VP+ level") with room to spare.
    top_skills: list[Annotated[str, StringConstraints(max_length=100)]] = Field(
        default_factory=list, max_length=20
    )
    featured_md: str | None = Field(default=None, max_length=8000)


class LinkedInExtractResult(BaseModel):
    extracted: bool


def _get_or_create_linkedin(db: Session, account_id: UUID) -> LinkedInProfile:
    """Flushes the lazy-created row, does NOT commit — the route owns the
    transaction (P1-16: the old in-helper commit could persist a blank
    profile mid-request and split the caller's write into two
    transactions)."""
    row = db.execute(
        select(LinkedInProfile).where(LinkedInProfile.account_id == account_id)
    ).scalar_one_or_none()
    if row is None:
        row = LinkedInProfile(account_id=account_id, headline="", top_skills=[])
        db.add(row)
        db.flush()
    return row


@router.get("/linkedin/profile", response_model=LinkedInProfileOut)
def get_linkedin_profile(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> LinkedInProfileOut:
    row = _get_or_create_linkedin(db, aid)
    # Snapshot before commit (expire-on-commit pattern), then commit so
    # the lazy-create still persists on a pure GET — behaviour-preserving
    # vs the old in-helper commit.
    out = _linkedin_out(db, aid, row)
    db.commit()
    return out


@router.put("/linkedin/profile", response_model=LinkedInProfileOut)
def update_linkedin_profile(
    body: LinkedInProfileIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> LinkedInProfileOut:
    row = _get_or_create_linkedin(db, aid)
    row.headline = body.headline
    row.about = body.about
    row.top_skills = body.top_skills
    row.featured_md = body.featured_md
    db.commit()
    db.refresh(row)
    out = _linkedin_out(db, aid, row)  # snapshot before sync's second commit
    sync_linkedin_doc(db, aid)
    return out


@router.post("/linkedin/profile/generate", response_model=LinkedInProfileOut)
def generate_linkedin_profile(
    body: LinkedInGenerateIn | None = None,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    _paid: object = Depends(require_paid()),
    db: Session = Depends(get_db),
) -> LinkedInProfileOut:
    rate_limit.check(aid)
    try:
        generated = linkedin_agent.generate_linkedin(
            db, aid, include_looking_for=body.include_looking_for if body else None
        )
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except LLMError as e:
        # P0 #13: don't leak Anthropic error detail to clients; log for
        # ops + return a fixed user-facing string.
        log.warning("LLM call failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e
    row = _get_or_create_linkedin(db, aid)
    row.headline = generated.get("headline", "")[:220]
    row.about = generated.get("about")
    row.top_skills = generated.get("top_skills", [])[:20]
    # featured_md is intentionally NOT overwritten by generate — it's
    # user-curated content (links, accolades) that the LLM has no business
    # rewriting from the strategy library.
    db.commit()
    db.refresh(row)
    out = _linkedin_out(db, aid, row)
    sync_linkedin_doc(db, aid)
    return out


@router.post(
    "/linkedin/profile/extract-from-markdown",
    response_model=LinkedInExtractResult,
)
def extract_linkedin_from_markdown(
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    db: Session = Depends(get_db),
) -> LinkedInExtractResult:
    """One-time migration: convert the legacy linkedin_docs.content_md into
    structured fields. Refuses (409) if the LinkedInProfile already carries
    a non-empty headline (the user has already populated structured data
    and we shouldn't clobber it).
    """
    rate_limit.check(aid)
    existing = db.execute(
        select(LinkedInProfile).where(LinkedInProfile.account_id == aid)
    ).scalar_one_or_none()
    # Refuse only when ALL four structured fields are populated — mirrors the
    # frontend's `profileEmpty` semantics. The previous "any field set"
    # check blocked the legitimate case of a user who typed a one-character
    # headline and tabbed out, then wanted to extract the rest from their
    # legacy draft. (Phase D postmortem.)
    if existing and (
        existing.headline.strip()
        and existing.about
        and existing.top_skills
        and existing.featured_md
    ):
        raise HTTPException(
            status_code=409,
            detail="linkedin_profile already has structured data; refusing to extract",
        )

    doc = db.execute(
        select(LinkedInDoc).where(LinkedInDoc.account_id == aid)
    ).scalar_one_or_none()
    source_md = (doc.content_md if doc else "").strip()
    if not source_md:
        return LinkedInExtractResult(extracted=False)

    try:
        raw = enrich_agent.extract_linkedin_from_md(db, aid, source_md)
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except LLMError as e:
        # P0 #13: don't leak Anthropic error detail to clients; log for
        # ops + return a fixed user-facing string.
        log.warning("LLM call failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e
    try:
        parsed = LinkedInProfileIn(**raw)
    except ValidationError as e:
        log.warning("LinkedIn extraction schema invalid: %s", e)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e

    row = existing or LinkedInProfile(account_id=aid, headline="", top_skills=[])
    if existing is None:
        db.add(row)
    row.headline = parsed.headline
    row.about = parsed.about
    row.top_skills = parsed.top_skills
    row.featured_md = parsed.featured_md
    db.commit()
    # Refresh before crossing into sync_linkedin_doc's second commit. The
    # current return value doesn't touch `row`, but the documented
    # expire-on-commit pattern (3 variants now across Phases A/C/D) bites
    # future additions to this path. Defensive cost: one SELECT.
    db.refresh(row)
    sync_linkedin_doc(db, aid)
    return LinkedInExtractResult(extracted=True)


@router.get("/master-cvs", response_model=list[MasterCVOut])
def list_master_cvs(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> list[MasterCVOut]:
    rows = (
        db.execute(select(MasterCV).where(MasterCV.account_id == aid).order_by(MasterCV.variant))
        .scalars()
        .all()
    )
    # P1-12: the account-level dependency probe is identical for every
    # slot — compute it once for the whole list instead of per row.
    deps_max = _account_deps_max_updated(db, aid)
    out: list[MasterCVOut] = []
    for r in rows:
        m = MasterCVOut.model_validate(r)
        m.is_stale = _master_cv_is_stale(db, aid, r, account_deps_max=deps_max)
        out.append(m)
    return out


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

    # Validate configuration against the candidate's actual roles/achievements
    # BEFORE we touch the row, so a 422 doesn't leave a half-updated record.
    effective_role_ids = body.role_ids if body.role_ids is not None else list(row.role_ids)
    effective_achievements = (
        body.achievement_ids_by_role
        if body.achievement_ids_by_role is not None
        else dict(row.achievement_ids_by_role)
    )
    _validate_cv_configuration(db, aid, effective_role_ids, effective_achievements)

    if body.title is not None:
        row.title = body.title
    if body.content_md is not None:
        row.content_md = body.content_md
    if body.role_ids is not None:
        row.role_ids = body.role_ids
    if body.achievement_ids_by_role is not None:
        row.achievement_ids_by_role = body.achievement_ids_by_role
    if body.role_ids is not None or body.achievement_ids_by_role is not None:
        # The user submitted their own role/achievement selection — the
        # config is no longer coach-provenance. Clears the coach-built
        # banner + fallback badge (migration 0138).
        row.config_source = None
    if body.target_audience is not None:
        row.target_audience = body.target_audience or None
    if body.positioning_override is not None:
        row.positioning_override = body.positioning_override or None
    db.commit()
    db.refresh(row)
    # Per-field scan (2026-06-05 review follow-up, same fix as the coach
    # save-to-library audit loop): the old scan_many + prefer-content_md
    # heuristic could attribute a title-only match to content_md, giving
    # admin moderation a raw_value that doesn't contain the pattern.
    for field, text in (("content_md", body.content_md), ("title", body.title)):
        if not text:
            continue
        matched = injection_filter.scan(text)
        if matched:
            injection_filter.flag(db, aid, "PUT /strategy/master-cvs", field, text, matched)
    return MasterCVOut.model_validate(row)


@router.post("/master-cvs/{slot}/compose", response_model=MasterCVOut)
def compose_master_cv(
    slot: str,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    account: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> MasterCVOut:
    """Run the cv_composer agent against the slot's saved configuration and
    persist the result into content_md. The configuration must have been
    saved via PUT before calling this — compose doesn't take a request body;
    it reads what was previously stored. This makes compose idempotent and
    cacheable (same config → same prompt → same result modulo LLM nondet).

    Paid feature, with one exception: the FIRST compose of a slot the coach
    just configured (coach_synthesis v7, 0253 — the summary no longer writes
    the CV, save-to-library leaves the slot empty with `composed_at` NULL).
    That replaces the CV the coach session used to write for free, so it
    stays free; once composed, `composed_at` is set and any recompose is
    paid again. The coach provenance is kept on that first compose.
    """
    if slot not in CV_SLOTS:
        raise HTTPException(status_code=400, detail=f"Invalid slot, must be one of {CV_SLOTS}")
    rate_limit.check(aid)
    row = db.execute(
        select(MasterCV).where(MasterCV.account_id == aid, MasterCV.variant == slot)
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Slot not found")
    coach_first_compose = (
        row.config_source in ("coach", "coach_fallback")
        and row.composed_at is None
        and not (row.content_md or "").strip()
    )
    if not coach_first_compose and not has_plan(account, *PAID_TIERS):
        # Same fixed copy as require_plan.
        raise HTTPException(status_code=402, detail="Upgrade required")

    try:
        md = cv_composer_agent.compose_master_cv(
            db,
            aid,
            role_ids=list(row.role_ids),
            achievement_ids_by_role=dict(row.achievement_ids_by_role),
            target_audience=row.target_audience,
            positioning_override=row.positioning_override,
        )
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except LLMError as e:
        # P0 #13: don't leak Anthropic error detail to clients; log for
        # ops + return a fixed user-facing string.
        log.warning("LLM call failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e

    row.content_md = md
    row.composed_at = datetime.now(UTC)
    # Postmortem 2026-06-05 (0138 review blocker): a user-initiated
    # Recompose overwrites the coach-written content, so the coach
    # provenance no longer describes what's in the slot. Without this
    # clear, the "built by your coach on <date>" banner survives the
    # Recompose AND shows the Recompose date instead of the session date.
    # The coach's own first compose (see docstring) keeps it: that CV is
    # still the coach's.
    if not coach_first_compose:
        row.config_source = None
    db.commit()
    db.refresh(row)
    out = MasterCVOut.model_validate(row)
    out.is_stale = _master_cv_is_stale(db, aid, row)
    return out


@router.post("/master-cvs/{slot}/set-linkedin-primary", response_model=MasterCVOut)
def set_linkedin_primary(
    slot: str,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> MasterCVOut:
    """Audit Tier 3 #2: mark this slot as the LinkedIn primary direction.
    Atomically demotes any current primary for the same account, then
    promotes this slot. Two writes in one transaction; the partial unique
    index on master_cvs is the safety net but the demote-first flow gives
    the user the expected "switch primary" UX rather than a 409.
    """
    if slot not in CV_SLOTS:
        raise HTTPException(status_code=400, detail=f"Invalid slot, must be one of {CV_SLOTS}")
    row = db.execute(
        select(MasterCV).where(MasterCV.account_id == aid, MasterCV.variant == slot)
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Slot not found")
    # Demote any sibling currently flagged primary. Ignored on slots that
    # are already FALSE; partial unique index doesn't care about FALSE rows.
    db.execute(
        update(MasterCV)
        .where(
            MasterCV.account_id == aid,
            MasterCV.variant != slot,
            MasterCV.is_linkedin_primary.is_(True),
        )
        .values(is_linkedin_primary=False)
    )
    row.is_linkedin_primary = True
    db.commit()
    db.refresh(row)
    out = MasterCVOut.model_validate(row)
    out.is_stale = _master_cv_is_stale(db, aid, row)
    return out


@router.post("/master-cvs/{slot}/unset-linkedin-primary", response_model=MasterCVOut)
def unset_linkedin_primary(
    slot: str,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> MasterCVOut:
    """Clear the LinkedIn primary flag on this slot. No-op if already
    FALSE. Leaves the account with no primary set — LinkedIn generation
    reverts to the all-slots fallback until the user picks one again."""
    if slot not in CV_SLOTS:
        raise HTTPException(status_code=400, detail=f"Invalid slot, must be one of {CV_SLOTS}")
    row = db.execute(
        select(MasterCV).where(MasterCV.account_id == aid, MasterCV.variant == slot)
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Slot not found")
    row.is_linkedin_primary = False
    db.commit()
    db.refresh(row)
    out = MasterCVOut.model_validate(row)
    out.is_stale = _master_cv_is_stale(db, aid, row)
    return out


@router.post("/master-cvs/{slot}/clear", response_model=MasterCVOut)
def clear_master_cv(
    slot: str,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> MasterCVOut:
    """Reset the slot to its seeded-at-signup state. Slots are fixed rows
    (never created/deleted), so "wipe this CV" is a full-field reset, not
    a DELETE: content, title, recompose config (roles/achievements/
    audience/override), composed_at (back to never-composed semantics —
    no stale banner, the empty-slot coach nudge returns), and coach
    provenance (config_source). Also demotes the LinkedIn primary flag:
    an empty slot left as primary would feed the LinkedIn generator a
    misleading "Generated from <slot>" framing — same rationale as the
    UI disabling the toggle on uncomposed slots.

    No LLM call → no subscription gate / rate limit, matching the PUT
    this complements.
    """
    if slot not in CV_SLOTS:
        raise HTTPException(status_code=400, detail=f"Invalid slot, must be one of {CV_SLOTS}")
    row = db.execute(
        select(MasterCV).where(MasterCV.account_id == aid, MasterCV.variant == slot)
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Slot not found")
    row.title = ""
    row.content_md = ""
    row.role_ids = []
    row.achievement_ids_by_role = {}
    row.target_audience = None
    row.positioning_override = None
    row.composed_at = None
    row.config_source = None
    row.is_linkedin_primary = False
    db.commit()
    db.refresh(row)
    # Never-composed rows are never stale (_master_cv_is_stale returns
    # False on composed_at IS NULL) — skip the recompute, return as-is.
    return MasterCVOut.model_validate(row)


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
    now = datetime.now(UTC)
    if not row:
        row = PositioningDoc(
            account_id=aid, content_md=body.content_md, user_edited_at=now,
        )
        db.add(row)
    else:
        row.content_md = body.content_md
        row.user_edited_at = now
    db.commit()
    matched = injection_filter.scan(body.content_md)
    if matched:
        injection_filter.flag(
            db, aid, "PUT /strategy/positioning", "content_md", body.content_md, matched
        )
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
    # Derived (Achievement.needs_metric): true when metric is empty and the
    # gap has not been dismissed. Drives the "Add a number" nudge in the UI.
    needs_metric: bool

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
        user_edited_at=datetime.now(UTC),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    # Per-field scan (2026-06-06 review S2): same pattern as the master-CV
    # PUT and coach save-to-library audits. Strictly better than the old
    # scan_many + find-the-matching-field generator: flags EVERY matching
    # field (not just the first label scan_many returned) and the flagged
    # raw always contains its own match.
    for field, text in (("title", body.title), ("context", body.context), ("metric", body.metric)):
        if not text:
            continue
        matched = injection_filter.scan(text)
        if matched:
            injection_filter.flag(
                db, aid, "POST /strategy/achievements/items", field, text, matched
            )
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
    item.user_edited_at = datetime.now(UTC)
    db.commit()
    db.refresh(item)
    # Per-field scan — see the POST endpoint above for the rationale.
    for field, text in (("title", body.title), ("context", body.context), ("metric", body.metric)):
        if not text:
            continue
        matched = injection_filter.scan(text)
        if matched:
            injection_filter.flag(
                db, aid, "PUT /strategy/achievements/items", field, text, matched
            )
    out = AchievementOut.model_validate(item)  # snapshot before sync's second commit
    sync_achievement_doc(db, aid)
    return out


@router.post("/achievements/items/{item_id}/dismiss-metric", response_model=AchievementOut)
def dismiss_achievement_metric(
    item_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AchievementOut:
    """Mark a number-less achievement as genuinely qualitative (golden-rule 4),
    suppressing the "Add a number" nudge. Idempotent — re-dismissing just
    refreshes the timestamp. Does not touch user_edited_at (this is not a
    content edit, so the extractor cooldown logic should not fire)."""
    item = db.get(Achievement, item_id)
    if not item or item.account_id != aid:
        raise HTTPException(status_code=404, detail="Achievement not found")
    item.metric_dismissed_at = datetime.now(UTC)
    db.commit()
    db.refresh(item)
    return AchievementOut.model_validate(item)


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
    _sub: UUID = Depends(require_good_standing),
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
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=str(e)) from e
    except LLMError as e:
        # P0 #13: don't leak Anthropic error detail to clients; log for
        # ops + return a fixed user-facing string.
        log.warning("LLM call failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e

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


# ──────────────────────────────────────────────────────────────────────────
# Career Direction Brief (migration 0065)
# ──────────────────────────────────────────────────────────────────────────


class CareerBriefOut(BaseModel):
    content_md: str
    composed_at: datetime | None
    has_pdf: bool
    is_stale: bool

    model_config = {"from_attributes": True}


def _career_brief_is_stale(db: Session, account_id: UUID, row: CareerBrief) -> bool:
    """Same shape as `_master_cv_is_stale`: never-composed rows are not
    stale (no banner needed until the user has asked for a brief). A
    composed brief is stale when ANY upstream signal has changed since
    `composed_at` — career_roles, achievements, positioning_docs,
    personality_results, OR a coach session was closed with synthesis.

    The personality + coach-synthesis dependencies are unique to the
    brief: master CVs don't read personality data, and they don't
    integrate the coach's direction synthesis. The brief does both, so
    edits to either should fire the staleness banner."""
    composed_at = row.composed_at
    if composed_at is None:
        return False

    max_role = db.execute(
        select(func.max(CareerRole.updated_at)).where(CareerRole.account_id == account_id)
    ).scalar_one_or_none()
    if max_role is not None and max_role > composed_at:
        return True

    max_ach = db.execute(
        select(func.max(Achievement.updated_at)).where(Achievement.account_id == account_id)
    ).scalar_one_or_none()
    if max_ach is not None and max_ach > composed_at:
        return True

    pos_updated_at = db.execute(
        select(PositioningDoc.updated_at).where(PositioningDoc.account_id == account_id)
    ).scalar_one_or_none()
    if pos_updated_at is not None and pos_updated_at > composed_at:
        return True

    max_personality = db.execute(
        select(func.max(PersonalityResult.taken_at)).where(
            PersonalityResult.account_id == account_id
        )
    ).scalar_one_or_none()
    if max_personality is not None and max_personality > composed_at:
        return True

    # Coach synthesis: any closed session with a non-null synthesis
    # whose updated_at is newer than composed_at counts as upstream
    # drift — the brief should re-incorporate the latest synthesis.
    max_synth = db.execute(
        select(func.max(CoachSession.updated_at)).where(
            CoachSession.account_id == account_id,
            CoachSession.status == "closed",
            CoachSession.synthesis.is_not(None),
        )
    ).scalar_one_or_none()
    if max_synth is not None and max_synth > composed_at:
        return True

    return False


@router.get("/career-brief", response_model=CareerBriefOut | None)
def get_career_brief(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> CareerBriefOut | None:
    """Returns the user's brief if one has been composed, or None
    (404 would be misleading — "no brief yet" is a valid state, not
    an error). Frontend dispatches on None vs. an object to show the
    Compose CTA vs. the rendered preview."""
    row = db.execute(
        select(CareerBrief).where(CareerBrief.account_id == aid)
    ).scalar_one_or_none()
    if row is None:
        return None
    return CareerBriefOut(
        content_md=row.content_md,
        composed_at=row.composed_at,
        has_pdf=bool(row.pdf_path and get_storage().exists(row.pdf_path)),
        is_stale=_career_brief_is_stale(db, aid, row),
    )


@router.post("/career-brief/compose", response_model=CareerBriefOut)
def compose_career_brief(
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    _paid: object = Depends(require_paid()),
    db: Session = Depends(get_db),
) -> CareerBriefOut:
    """Generate the markdown brief + render the PDF. Lazy-creates the
    `career_briefs` row on first compose. Overwrites the existing row
    on subsequent composes (single canonical artefact per account).

    Errors:
    - `BudgetExceeded` → 429 (per the existing convention).
    - `LLMError` → 502 with the fixed user-facing string.
    - `PDFError` → 502; the markdown is still persisted so the user
      can read it in the UI, but `pdf_path` stays NULL (the
      `has_pdf` flag reflects this and the download button hides).
    """
    try:
        md = career_brief_agent.compose_career_brief(db, aid)
    except BudgetExceeded as e:
        raise HTTPException(
            status_code=429,
            detail={"code": "budget_exceeded", "scope": e.scope, "message": str(e)},
        ) from e
    except LLMError as e:
        log.warning("career_brief LLM call failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e

    now = datetime.now(UTC)
    row = db.execute(
        select(CareerBrief).where(CareerBrief.account_id == aid)
    ).scalar_one_or_none()
    if row is None:
        row = CareerBrief(id=uuid4(), account_id=aid, content_md=md, composed_at=now)
        db.add(row)
    else:
        row.content_md = md
        row.composed_at = now

    # Render the PDF after the row is in the session so the file path
    # can be persisted in the same commit. PDF failure is logged but
    # not fatal — the markdown is the canonical artefact; the PDF is
    # a convenience download. `has_pdf` reflects the outcome.
    try:
        pdf_path = render_career_brief_pdf(account_id=aid, markdown=md)
        row.pdf_path = pdf_path
    except PDFError as e:
        log.warning("career_brief PDF render failed: %s", e)
        row.pdf_path = None

    db.commit()
    db.refresh(row)
    return CareerBriefOut(
        content_md=row.content_md,
        composed_at=row.composed_at,
        has_pdf=bool(row.pdf_path and get_storage().exists(row.pdf_path)),
        is_stale=False,
    )


@router.get("/career-brief/pdf")
def download_career_brief_pdf(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Response:
    """Streams the rendered PDF. 404 when no brief has been composed
    or the PDF render failed last time. The column holds an object *key*
    (namespaced under `{account_id}/`), so `serve_artifact` presigned-
    redirects to R2 (prod) or streams the bytes (local dev) — no
    filesystem path, so the old traversal guard is gone."""
    row = db.execute(
        select(CareerBrief).where(CareerBrief.account_id == aid)
    ).scalar_one_or_none()
    if row is None or not row.pdf_path:
        raise HTTPException(status_code=404, detail="No PDF available")
    return serve_artifact(
        row.pdf_path, PDF_MIME, "Career_Direction_Brief.pdf",
    )

