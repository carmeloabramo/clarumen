"""Human-coach surface: a coach's client roster and a client's sharing controls.

Two routers, one module, because they are two views of the same rows:

* ``router`` (``/practice/…``) — the coach. Gated by ``require_practitioner``.
* ``client_router`` (``/accounts/me/coaches/…``) — the client. Any account.

"Practitioner" in code = the human coach; ``/coach/…`` is the AI coach.

Reading a client's material: every such endpoint takes its client from
``deps.client_access(scope)`` — active link, owned by this coach, that scope
switched on, or 404. The roster itself exposes only the link (email, status,
which scopes are on). All client-content endpoints are read-only and return
explicit response models: a field reaches a coach only by being listed.
"""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import _emit_auth_event
from app.api.deps import client_access, current_account, require_practitioner
from app.config import settings
from app.db import get_db
from app.models.account import Account
from app.models.achievement import Achievement
from app.models.career_role import CareerRole
from app.models.job import Job
from app.models.practitioner_action import PractitionerAction
from app.models.practitioner_link import PractitionerLink
from app.models.strategy import CareerBaseDoc, CareerBrief, MasterCV, PositioningDoc
from app.services import injection_filter, mailer, practice, practice_brief, rate_limit

log = logging.getLogger(__name__)

router = APIRouter(prefix="/practice", tags=["practice"])
client_router = APIRouter(prefix="/accounts/me/coaches", tags=["practice"])


def _display_name(a: Account | None) -> str:
    if a is None:
        return ""
    full = " ".join(p for p in (a.first_name, a.last_name) if p).strip()
    return full or (a.name or "").strip()


#: Codes that are a problem with what was typed (422) rather than a conflict
#: with the current state (409).
_INPUT_ERRORS = {"empty_action", "action_rejected"}


def _http(e: practice.PracticeError) -> HTTPException:
    status_code = 404 if e.code == "not_found" else 422 if e.code in _INPUT_ERRORS else 409
    return HTTPException(status_code=status_code, detail={"code": e.code, "message": e.message})


# ── coach side ───────────────────────────────────────────────────────────────


class ClientLinkOut(BaseModel):
    id: UUID
    client_email: str
    client_name: str | None
    status: str
    share_profile: bool
    share_strategy: bool
    share_search: bool
    invited_at: datetime
    responded_at: datetime | None
    last_viewed_at: datetime | None

    @classmethod
    def build(cls, link: PractitionerLink, client: Account | None) -> ClientLinkOut:
        # The client's name and current email are shown only once they have
        # accepted. Before that — and after a decline or revocation — the
        # coach sees just the address they typed themselves.
        linked = link.status == "active" and client is not None
        return cls(
            id=link.id,
            client_email=client.email if linked else link.client_email,
            client_name=(_display_name(client) or None) if linked else None,
            status=link.status,
            share_profile=link.share_profile,
            share_strategy=link.share_strategy,
            share_search=link.share_search,
            invited_at=link.invited_at,
            responded_at=link.responded_at,
            last_viewed_at=link.last_viewed_at,
        )


class InviteIn(BaseModel):
    email: EmailStr
    note: str | None = Field(default=None, max_length=practice.MAX_NOTE_CHARS)


@router.get("/clients", response_model=list[ClientLinkOut])
def list_clients(
    me: Account = Depends(require_practitioner),
    db: Session = Depends(get_db),
) -> list[ClientLinkOut]:
    return [ClientLinkOut.build(link, client) for link, client in practice.roster(db, me.id)]


@router.post("/invites", response_model=ClientLinkOut, status_code=201)
def invite_client(
    body: InviteIn,
    request: Request,
    me: Account = Depends(require_practitioner),
    db: Session = Depends(get_db),
) -> ClientLinkOut:
    # An invitation sends email to an address the coach chose. Capped per
    # coach per day so a coach account cannot be used as a mail cannon, and
    # per recipient so one address cannot be re-mailed repeatedly.
    rate_limit.check_keyed(
        "practice_invite", str(me.id), max_calls=30, window_seconds=86400,
        detail="You've sent a lot of invitations today — please try again tomorrow.",
    )
    email = practice.normalise_email(str(body.email))
    rate_limit.check_keyed(
        "practice_invite_to", f"{me.id}:{email}", max_calls=3, window_seconds=86400,
        detail="This person has already been invited recently.",
    )
    try:
        link, send_email = practice.invite(db, me, email, body.note)
    except practice.PracticeError as e:
        raise _http(e) from e
    _emit_auth_event(
        db, account_id=me.id, event_type="practice_invite_sent", request=request,
        meta={"link_id": str(link.id)},
    )
    db.commit()
    db.refresh(link)

    # Best-effort and after the commit, like the other notices: the invitation
    # exists (the client sees it on sign-in) even if the mail provider is down.
    if send_email:
        try:
            mailer.send_practice_invite(
                to=link.client_email,
                coach_name=_display_name(me) or me.email,
                note=link.note,
                base_url=settings.base_url,
                language=me.interface_language or "en",
            )
        except Exception:
            log.exception("practice: invitation email not sent for link=%s", link.id)
    return ClientLinkOut.build(link, None)


@router.delete("/clients/{link_id}", status_code=204)
def remove_client(
    link_id: UUID,
    request: Request,
    me: Account = Depends(require_practitioner),
    db: Session = Depends(get_db),
) -> Response:
    try:
        link = practice.remove_by_practitioner(db, me.id, link_id)
    except practice.PracticeError as e:
        raise _http(e) from e
    # Recorded against the client too, when there is one: it is their data
    # the access was to.
    _emit_auth_event(
        db, account_id=link.client_account_id or me.id,
        event_type="practice_link_ended", request=request,
        meta={"link_id": str(link.id), "by": "practitioner"},
    )
    db.commit()
    return Response(status_code=204)


# ── coach side: reading what a client shares ─────────────────────────────────
#
# Every route below takes `link` from `client_access(...)`. Do not add a
# route here that reads client data any other way —
# tests/api/test_practice_access.py fails if one does.


class BriefJob(BaseModel):
    id: UUID
    title: str
    company: str
    outcome_reason: str | None = None


class BriefProfile(BaseModel):
    has_career_base: bool
    career_base_updated_at: datetime | None
    career_base_changed: bool
    roles: int
    achievements: int
    achievements_without_metric: int
    new_achievements: list[str]
    new_achievements_count: int


class BriefMasterCV(BaseModel):
    variant: str
    title: str
    updated_at: datetime | None
    changed: bool


class BriefStrategy(BaseModel):
    has_positioning: bool
    positioning_updated_at: datetime | None
    positioning_changed: bool
    has_career_brief: bool
    career_brief_composed_at: datetime | None
    career_brief_changed: bool
    master_cvs: list[BriefMasterCV]


class BriefSearch(BaseModel):
    total: int
    by_status: dict[str, int]
    in_interview: list[BriefJob]
    open_offers: list[BriefJob]
    applied_since: list[BriefJob]
    applied_since_count: int
    outcomes_since: list[BriefJob]
    outcomes_since_count: int


class BriefActions(BaseModel):
    """The coach's own actions for this client — not a share scope, so
    always present on an active link."""

    open: int
    overdue: int
    done_since: list[str]
    done_since_count: int
    dropped_since: list[str]
    dropped_since_count: int


class ClientBriefOut(BaseModel):
    """`profile` / `strategy` / `search` are null when the client has not
    shared that scope — "not shared", which is different from "empty"."""

    since: datetime | None
    stage: str
    actions: BriefActions
    profile: BriefProfile | None
    strategy: BriefStrategy | None
    search: BriefSearch | None


class ClientOverviewOut(BaseModel):
    client: ClientLinkOut
    brief: ClientBriefOut


@router.get("/clients/{link_id}", response_model=ClientOverviewOut)
def client_overview(
    link: PractitionerLink = Depends(client_access()),
    db: Session = Depends(get_db),
) -> ClientOverviewOut:
    """The before-session brief: where the client is and what moved since the
    coach last marked them as reviewed. Built only from shared scopes."""
    client = db.get(Account, link.client_account_id)
    return ClientOverviewOut(
        client=ClientLinkOut.build(link, client),
        brief=ClientBriefOut(**practice_brief.build_brief(db, link)),
    )


@router.post("/clients/{link_id}/reviewed", response_model=ClientLinkOut)
def mark_client_reviewed(
    link: PractitionerLink = Depends(client_access()),
    db: Session = Depends(get_db),
) -> ClientLinkOut:
    """The coach's own "I'm caught up" marker — the point the next brief
    measures "what changed" from. Explicit rather than set on every view, so
    reloading the page before a session does not erase what was new."""
    link.last_viewed_at = datetime.now(UTC)
    db.commit()
    db.refresh(link)
    return ClientLinkOut.build(link, db.get(Account, link.client_account_id))


class ActionOut(BaseModel):
    id: UUID
    text: str
    due_date: date | None
    status: str
    client_note: str | None
    created_at: datetime
    resolved_at: datetime | None

    @classmethod
    def build(cls, a: PractitionerAction) -> ActionOut:
        return cls(
            id=a.id, text=a.text, due_date=a.due_date, status=a.status,
            client_note=a.client_note, created_at=a.created_at, resolved_at=a.resolved_at,
        )


class ActionIn(BaseModel):
    text: str = Field(min_length=1, max_length=practice.MAX_ACTION_CHARS)
    due_date: date | None = None


@router.get("/clients/{link_id}/actions", response_model=list[ActionOut])
def list_client_actions(
    link: PractitionerLink = Depends(client_access()),
    db: Session = Depends(get_db),
) -> list[ActionOut]:
    return [ActionOut.build(a) for a in practice.actions_for_link(db, link)]


@router.post("/clients/{link_id}/actions", response_model=ActionOut, status_code=201)
def add_client_action(
    body: ActionIn,
    link: PractitionerLink = Depends(client_access()),
    db: Session = Depends(get_db),
) -> ActionOut:
    """Set a next step for the client. It appears on their Home, and their AI
    coach will check in on it — so the text is screened before it is saved."""
    rate_limit.check_keyed(
        "practice_action", str(link.practitioner_account_id), max_calls=60, window_seconds=3600,
    )
    try:
        action = practice.add_action(db, link, body.text, body.due_date)
    except practice.PracticeError as e:
        raise _http(e) from e
    db.commit()
    db.refresh(action)
    return ActionOut.build(action)


@router.delete("/clients/{link_id}/actions/{action_id}", status_code=204)
def withdraw_client_action(
    action_id: UUID,
    link: PractitionerLink = Depends(client_access()),
    db: Session = Depends(get_db),
) -> Response:
    try:
        practice.withdraw_action(db, link, action_id)
    except practice.PracticeError as e:
        raise _http(e) from e
    db.commit()
    return Response(status_code=204)


class SharedRole(BaseModel):
    id: UUID
    company: str
    title: str
    start_date: date | None
    end_date: date | None
    location: str | None
    summary: str | None
    summary_bullets: list[str]


class SharedAchievement(BaseModel):
    id: UUID
    role_id: UUID | None
    title: str
    context: str | None
    metric: str | None
    skills: list[str]


class SharedProfileOut(BaseModel):
    career_base_md: str
    career_base_updated_at: datetime | None
    roles: list[SharedRole]
    achievements: list[SharedAchievement]


@router.get("/clients/{link_id}/profile", response_model=SharedProfileOut)
def client_profile(
    link: PractitionerLink = Depends(client_access("profile")),
    db: Session = Depends(get_db),
) -> SharedProfileOut:
    cid = link.client_account_id
    base = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.account_id == cid)
    ).scalar_one_or_none()
    roles = db.execute(
        select(CareerRole).where(CareerRole.account_id == cid)
        .order_by(
            CareerRole.start_date.desc().nulls_last(), CareerRole.created_at, CareerRole.id
        )
    ).scalars().all()
    achievements = db.execute(
        select(Achievement).where(Achievement.account_id == cid)
        .order_by(Achievement.created_at.desc())
    ).scalars().all()
    return SharedProfileOut(
        career_base_md=(base.content_md if base else "") or "",
        career_base_updated_at=base.updated_at if base else None,
        roles=[
            SharedRole(
                id=r.id, company=r.company, title=r.title, start_date=r.start_date,
                end_date=r.end_date, location=r.location, summary=r.summary,
                summary_bullets=list(r.summary_bullets or []),
            )
            for r in roles
        ],
        achievements=[
            SharedAchievement(
                id=a.id, role_id=a.role_id, title=a.title, context=a.context,
                metric=a.metric, skills=list(a.skills or []),
            )
            for a in achievements
        ],
    )


class SharedMasterCV(BaseModel):
    variant: str
    title: str
    content_md: str
    updated_at: datetime | None


class SharedStrategyOut(BaseModel):
    positioning_md: str
    positioning_updated_at: datetime | None
    career_brief_md: str
    career_brief_composed_at: datetime | None
    master_cvs: list[SharedMasterCV]


@router.get("/clients/{link_id}/strategy", response_model=SharedStrategyOut)
def client_strategy(
    link: PractitionerLink = Depends(client_access("strategy")),
    db: Session = Depends(get_db),
) -> SharedStrategyOut:
    cid = link.client_account_id
    positioning = db.execute(
        select(PositioningDoc).where(PositioningDoc.account_id == cid)
    ).scalar_one_or_none()
    brief = db.execute(
        select(CareerBrief).where(CareerBrief.account_id == cid)
    ).scalar_one_or_none()
    cvs = db.execute(
        select(MasterCV).where(MasterCV.account_id == cid).order_by(MasterCV.variant)
    ).scalars().all()
    return SharedStrategyOut(
        positioning_md=(positioning.content_md if positioning else "") or "",
        positioning_updated_at=positioning.updated_at if positioning else None,
        career_brief_md=(brief.content_md if brief else "") or "",
        career_brief_composed_at=brief.composed_at if brief else None,
        master_cvs=[
            SharedMasterCV(
                variant=cv.variant, title=cv.title or "", content_md=cv.content_md,
                updated_at=cv.updated_at,
            )
            for cv in cvs
            if (cv.content_md or "").strip()
        ],
    )


class SharedJob(BaseModel):
    """One application as the coach sees it. Deliberately NOT here: the job
    ad text, the fit assessment and its score, interview prep, the client's
    private notes and their free-text outcome note. "Job search" was described to the
    client as the pipeline, outcomes and the tailored documents — and that
    is what this is."""

    id: UUID
    title: str
    company: str
    location: str
    status: str
    applied_at: datetime | None
    outcome_reason: str | None
    pass_driver: str | None
    outcome_recorded_at: datetime | None
    has_tailored_cv: bool
    has_cover_letter: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def build(cls, j: Job) -> SharedJob:
        return cls(
            id=j.id, title=j.title or "", company=j.company or "", location=j.location or "",
            status=j.status, applied_at=j.applied_at,
            outcome_reason=j.outcome_reason, pass_driver=j.pass_driver,
            outcome_recorded_at=j.outcome_recorded_at,
            has_tailored_cv=bool((j.tailored_cv_md or "").strip()),
            has_cover_letter=bool((j.cover_letter_md or "").strip()),
            created_at=j.created_at, updated_at=j.updated_at,
        )


class SharedJobDocumentsOut(BaseModel):
    job: SharedJob
    tailored_cv_md: str
    cover_letter_md: str


@router.get("/clients/{link_id}/search", response_model=list[SharedJob])
def client_search(
    link: PractitionerLink = Depends(client_access("search")),
    db: Session = Depends(get_db),
) -> list[SharedJob]:
    jobs = db.execute(
        select(Job).where(Job.account_id == link.client_account_id)
        .order_by(Job.updated_at.desc())
    ).scalars().all()
    return [SharedJob.build(j) for j in jobs]


@router.get("/clients/{link_id}/search/{job_id}", response_model=SharedJobDocumentsOut)
def client_job_documents(
    job_id: UUID,
    link: PractitionerLink = Depends(client_access("search")),
    db: Session = Depends(get_db),
) -> SharedJobDocumentsOut:
    job = db.get(Job, job_id)
    # The job must belong to THIS link's client. Without the account check a
    # coach with any one client could read any job by guessing its id.
    if job is None or job.account_id != link.client_account_id:
        raise HTTPException(status_code=404, detail="Not found")
    return SharedJobDocumentsOut(
        job=SharedJob.build(job),
        tailored_cv_md=job.tailored_cv_md or "",
        cover_letter_md=job.cover_letter_md or "",
    )


# ── client side ──────────────────────────────────────────────────────────────


class CoachLinkOut(BaseModel):
    id: UUID
    coach_name: str
    coach_email: str
    status: str
    note: str | None
    share_profile: bool
    share_strategy: bool
    share_search: bool
    invited_at: datetime
    responded_at: datetime | None

    @classmethod
    def build(cls, link: PractitionerLink, coach: Account) -> CoachLinkOut:
        return cls(
            id=link.id,
            coach_name=_display_name(coach) or coach.email,
            coach_email=coach.email,
            status=link.status,
            note=link.note,
            share_profile=link.share_profile,
            share_strategy=link.share_strategy,
            share_search=link.share_search,
            invited_at=link.invited_at,
            responded_at=link.responded_at,
        )


class ScopesIn(BaseModel):
    """What the client agrees to share. All default to off: sharing is opt-in
    per scope, and accepting with everything off is a valid choice."""

    share_profile: bool = False
    share_strategy: bool = False
    share_search: bool = False


class ScopesPatch(BaseModel):
    share_profile: bool | None = None
    share_strategy: bool | None = None
    share_search: bool | None = None


def _scope_meta(link: PractitionerLink) -> dict:
    return {
        "link_id": str(link.id),
        "practitioner": str(link.practitioner_account_id),
        "profile": link.share_profile,
        "strategy": link.share_strategy,
        "search": link.share_search,
    }


def _coach_of(db: Session, link: PractitionerLink) -> Account:
    coach = db.get(Account, link.practitioner_account_id)
    if coach is None:  # FK is CASCADE, so this cannot outlive the coach
        raise HTTPException(status_code=404, detail="Not found")
    return coach


@client_router.get("", response_model=list[CoachLinkOut])
def my_coaches(
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> list[CoachLinkOut]:
    return [CoachLinkOut.build(link, coach) for link, coach in practice.links_for_client(db, me)]


@client_router.post("/{link_id}/accept", response_model=CoachLinkOut)
def accept_invitation(
    link_id: UUID,
    body: ScopesIn,
    request: Request,
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> CoachLinkOut:
    try:
        link = practice.accept(
            db, me, link_id,
            share_profile=body.share_profile,
            share_strategy=body.share_strategy,
            share_search=body.share_search,
        )
    except practice.PracticeError as e:
        raise _http(e) from e
    # The consent record: who was granted what, when, from where. Append-only
    # and kept when the link is later revoked.
    _emit_auth_event(
        db, account_id=me.id, event_type="practice_sharing_granted", request=request,
        meta=_scope_meta(link),
    )
    db.commit()
    db.refresh(link)
    return CoachLinkOut.build(link, _coach_of(db, link))


@client_router.post("/{link_id}/decline", status_code=204)
def decline_invitation(
    link_id: UUID,
    request: Request,
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> Response:
    try:
        link = practice.decline(db, me, link_id)
    except practice.PracticeError as e:
        raise _http(e) from e
    _emit_auth_event(
        db, account_id=me.id, event_type="practice_invite_declined", request=request,
        meta={"link_id": str(link.id)},
    )
    db.commit()
    return Response(status_code=204)


@client_router.patch("/{link_id}", response_model=CoachLinkOut)
def update_sharing(
    link_id: UUID,
    body: ScopesPatch,
    request: Request,
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> CoachLinkOut:
    try:
        link = practice.set_scopes(
            db, me, link_id,
            share_profile=body.share_profile,
            share_strategy=body.share_strategy,
            share_search=body.share_search,
        )
    except practice.PracticeError as e:
        raise _http(e) from e
    _emit_auth_event(
        db, account_id=me.id, event_type="practice_sharing_changed", request=request,
        meta=_scope_meta(link),
    )
    db.commit()
    db.refresh(link)
    return CoachLinkOut.build(link, _coach_of(db, link))


@client_router.delete("/{link_id}", status_code=204)
def stop_sharing(
    link_id: UUID,
    request: Request,
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> Response:
    try:
        link = practice.revoke_by_client(db, me, link_id)
    except practice.PracticeError as e:
        raise _http(e) from e
    _emit_auth_event(
        db, account_id=me.id, event_type="practice_link_ended", request=request,
        meta={"link_id": str(link.id), "by": "client"},
    )
    db.commit()
    return Response(status_code=204)


# ── client side: actions my coach set ────────────────────────────────────────

actions_router = APIRouter(prefix="/accounts/me/coach-actions", tags=["practice"])


class MyActionOut(BaseModel):
    id: UUID
    coach_name: str
    text: str
    due_date: date | None
    created_at: datetime


class ResolveIn(BaseModel):
    status: Literal["done", "dropped"]
    note: str | None = Field(default=None, max_length=practice.MAX_ACTION_NOTE_CHARS)


@actions_router.get("", response_model=list[MyActionOut])
def my_coach_actions(
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> list[MyActionOut]:
    """Open actions from the coaches this account currently shares with."""
    return [
        MyActionOut(
            id=a.id, coach_name=_display_name(coach) or coach.email, text=a.text,
            due_date=a.due_date, created_at=a.created_at,
        )
        for a, coach in practice.open_actions_for_client(db, me.id)
    ]


@actions_router.post("/{action_id}/resolve", status_code=204)
def resolve_coach_action(
    action_id: UUID,
    body: ResolveIn,
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> Response:
    try:
        practice.resolve_action(db, me, action_id, body.status, body.note)
    except practice.PracticeError as e:
        raise _http(e) from e
    # The note is the client's own text and their coach will read it; flag
    # (not block) on the same filter every other free-text field uses.
    matched = injection_filter.scan(body.note)
    if matched:
        injection_filter.flag(
            db, me.id, "POST /accounts/me/coach-actions/resolve", "note", body.note, matched
        )
    db.commit()
    return Response(status_code=204)
