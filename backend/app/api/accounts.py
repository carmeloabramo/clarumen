"""Account-level routes — `/accounts/me/*`.

Replaces the former `/profiles/*` surface from Phase 1.8's profile collapse.
Every route operates on the current authenticated account.
"""
import json
import logging
import math
import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.api.auth import _emit_auth_event
from app.api.deps import current_account_id, require_good_standing
from app.config import settings
from app.db import get_db
from app.models.access_request import AccessRequest
from app.models.account import Account, compose_full_name
from app.models.achievement import Achievement
from app.models.background import (
    Credential,
    Education,
    Interest,
    Patent,
    Publication,
    Volunteering,
)
from app.models.career_role import CareerRole
from app.models.coach_commitment import CoachCommitment
from app.models.coach_extraction import CoachExtractionProposal
from app.models.coach_memory import CoachMemory, CoachMemoryEntry
from app.models.coach_session import CoachSession
from app.models.feedback import Feedback
from app.models.job import Job, JobEvent
from app.models.linkedin_profile import LinkedInProfile
from app.models.mock_interview import MockInterviewSession, MockInterviewTurn
from app.models.mood import MoodLog
from app.models.pay_survey import PaySurveyResponse
from app.models.practitioner_action import PractitionerAction
from app.models.profile_preference import ProfilePreference
from app.models.profile_signal import ProfileSignal
from app.models.reflection import WeeklyReflection
from app.models.strategy import (
    AchievementDoc,
    CareerBaseDoc,
    CareerBrief,
    LinkedInDoc,
    MasterCV,
    PersonalityResult,
    PositioningDoc,
)
from app.models.withdrawal import WithdrawalRequest
from app.services import (
    billing,
    injection_filter,
    next_steps,
    practice,
    profile_signals,
    rate_limit,
)
from app.services.quotas import is_free
from app.services.seed import CV_SLOTS, DEFAULT_CV_TITLES
from app.services.session import COOKIE_NAME
from app.services.storage import get_storage

log = logging.getLogger(__name__)


def _iso_monday(d: date) -> date:
    """Monday (date) of the ISO week containing `d`.

    Caller is responsible for passing a UTC-derived date — week boundaries
    silently shift if a local date is passed. We compute `d.weekday()`
    which returns 0 for Monday, identical to `isoweekday() - 1`.
    """
    return d - timedelta(days=d.weekday())


def _utc_day_window(d: date) -> tuple[datetime, datetime]:
    """Half-open UTC range [start, next-day-start) for the given date.

    Used for daily-idempotency predicates on TIMESTAMPTZ columns. Avoids
    Postgres `date(timestamptz)`, which evaluates against the session
    timezone GUC and would break the invariant on any non-UTC server.
    """
    start = datetime.combine(d, datetime.min.time(), tzinfo=UTC)
    return start, start + timedelta(days=1)


def _prev_status_by_job(
    rows: Iterable[tuple[UUID, dict | None]],
) -> dict[UUID, str | None]:
    """First status_change payload per job wins — feed rows newest-first.

    Pure so the Home open-loops shape is unit-testable: the chips lead with
    the reason the previous column implies (To assess → passed,
    Applied → no_reply, Interview → after_interview)."""
    out: dict[UUID, str | None] = {}
    for job_id, payload in rows:
        if job_id in out:
            continue
        prev = payload.get("from") if isinstance(payload, dict) else None
        out[job_id] = prev if isinstance(prev, str) else None
    return out


_OPEN_LOOP_WINDOW = timedelta(days=30)
_OPEN_LOOP_MAX_OUTCOMES = 5
_OPEN_LOOP_MAX_COMMITMENTS = 3


def _json_serial(obj: object) -> object:
    if isinstance(obj, datetime):
        return obj.isoformat()
    # Check after `datetime` — `datetime` is a subclass of `date`, so the
    # order matters only in that the more specific branch must come first.
    # Plain `date` (not `datetime`) is what education/credential/
    # volunteering/patent Date columns actually hold (docs/02-data-model.md's
    # month-precision Date columns) and was previously unhandled here,
    # raising a TypeError json.dumps surfaced as an uncaught 500 on
    # GET /accounts/me/export for any account with one of those fields set.
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Not JSON serializable: {type(obj)}")


router = APIRouter(prefix="/accounts", tags=["accounts"])


# Session-coalescing window for the "since last visit" delta. If the
# user reloads /home within this window, we don't advance last_home_at —
# otherwise rapid reloads (or a same-session navigation back to /home)
# would reset the baseline to "now" and silently swallow deltas. The
# first /home load of a sitting becomes the stable baseline.
_LAST_HOME_DEBOUNCE = timedelta(minutes=5)


def _quota_snapshot(
    a: Account, db: Session | None = None
) -> dict[str, dict[str, int | None]]:
    """Per-kind {used, limit, remaining} for the client. `limit`/`remaining` are
    None for unlimited (paid or billing-exempt), because JSON has no infinity
    and `null` reads as "no ceiling" more clearly than a sentinel number."""
    from app.services.quotas import _FREE_LIMITS, free_limits, monthly_quota

    limits = free_limits(db) if db is not None else None
    out: dict[str, dict[str, int | None]] = {}
    for kind in _FREE_LIMITS:
        used, limit = monthly_quota(a, kind, limits)  # type: ignore[arg-type]
        # Counters are NOT NULL in the DB but None on an Account that has not
        # been flushed yet — a shape a real request can hit on the signup path,
        # not just in tests. Treat unset as zero rather than raising.
        used = used or 0
        unlimited = limit == math.inf
        out[kind] = {
            "used": used,
            "limit": None if unlimited else int(limit),
            "remaining": None if unlimited else max(0, int(limit) - used),
        }
    return out


class AccountMeOut(BaseModel):
    id: UUID
    email: str
    name: str
    first_name: str | None
    last_name: str | None
    phone: str | None
    location: str | None
    linkedin_url: str | None
    website: str | None
    is_admin: bool
    #: A human career coach — unlocks the /practice surface in the UI.
    is_practitioner: bool
    #: A sample account opened from /admin/demo — the UI shows the demo banner.
    is_demo: bool
    subscription_status: str
    plan_tier: str
    #: True when this account is exempt from billing (comp access). Separate
    #: from plan_tier because plan_tier becomes Stripe-owned. Migration 0196.
    billing_exempt: bool
    #: Remaining allowance per quota kind, or null for unlimited. Exposed so the
    #: client can show "3 of 10 used" instead of letting users discover a limit
    #: only by hitting the wall — the read helpers in quotas.py existed with
    #: zero callers until 2026-08-22. A limit nobody can see converts worse than
    #: one they can watch depleting, and it is also the only way usage data ever
    #: becomes visible enough to calibrate the limits against.
    quotas: dict[str, dict[str, int | None]]
    intent_path: str
    interface_language: str
    cv_language: str
    mood_tracking_consent: bool
    coach_consent: bool
    #: Cross-tab learning switch (migration 0226).
    profile_learning: bool

    @classmethod
    def from_model(cls, a: Account, db: Session | None = None) -> "AccountMeOut":
        return cls(
            id=a.id,
            email=a.email,
            name=a.name or "",
            first_name=a.first_name,
            last_name=a.last_name,
            phone=a.phone,
            location=a.location,
            linkedin_url=a.linkedin_url,
            website=a.website,
            is_admin=a.is_admin,
            is_practitioner=a.is_practitioner or False,
            is_demo=a.is_demo or False,
            subscription_status=a.subscription_status,
            plan_tier=a.plan_tier,
            # `or False` for the same reason as the quota counters: the
            # column default applies on INSERT, so an Account that has not
            # been flushed still reads None here.
            billing_exempt=a.billing_exempt or False,
            quotas=_quota_snapshot(a, db),
            intent_path=a.intent_path or "",
            interface_language=a.interface_language,
            cv_language=a.cv_language,
            mood_tracking_consent=a.mood_tracking_consent_at is not None,
            coach_consent=a.coach_consent_at is not None,
            # `is not False`: an unflushed Account reads None, which is "on".
            profile_learning=a.profile_learning_enabled is not False,
        )


class AccountUpdate(BaseModel):
    # Name parts are the source of truth; `name` is derived from them on write.
    first_name: str | None = Field(default=None, max_length=60)
    last_name: str | None = Field(default=None, max_length=60)
    # Contact details (migration 0117). Empty string clears the field; None
    # leaves it unchanged. URL fields are shape-checked at the API layer.
    phone: str | None = Field(default=None, max_length=40)
    location: str | None = Field(default=None, max_length=200)
    linkedin_url: str | None = Field(default=None, max_length=300)
    website: str | None = Field(default=None, max_length=300)
    # Cross-tab learning switch. None leaves it unchanged; False also deletes
    # the signals not yet folded in.
    profile_learning: bool | None = None

    @field_validator("linkedin_url", "website")
    @classmethod
    def _validate_url(cls, v: str | None) -> str | None:
        # None / empty are allowed (empty clears the field). A non-empty value
        # must look like a URL or bare domain: no whitespace, contains a dot.
        if v is None:
            return v
        s = v.strip()
        if not s:
            return s
        if " " in s or "." not in s:
            raise ValueError("must be a valid URL or domain")
        return s


@router.get("/me", response_model=AccountMeOut)
def get_me(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> AccountMeOut:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    return AccountMeOut.from_model(a, db)


@router.patch("/me", response_model=AccountMeOut)
def update_me(
    body: AccountUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AccountMeOut:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    # Name parts: a provided empty/whitespace string clears the part; None leaves
    # it unchanged. `name` is re-derived from the parts whenever either is touched.
    # The first name is required once set: a blank one can't clear it (the app
    # asks every nameless account for one, so clearing it would only bring the
    # prompt back). A blank first name on an account that has none is a no-op,
    # so a profile form saved before the name is filled in still saves the rest.
    if body.first_name is not None and not body.first_name.strip() and (a.first_name or "").strip():
        raise HTTPException(status_code=422, detail="First name is required.")
    name_touched = False
    for attr in ("first_name", "last_name"):
        val = getattr(body, attr)
        if val is not None:
            cleaned = val.strip()
            setattr(a, attr, cleaned or None)
            name_touched = True
    if name_touched:
        a.name = compose_full_name(a.first_name, a.last_name)
    # Contact fields: a provided empty/whitespace string clears the field
    # (stored NULL); None means "leave unchanged".
    for attr in ("phone", "location", "linkedin_url", "website"):
        val = getattr(body, attr)
        if val is not None:
            cleaned = val.strip()
            setattr(a, attr, cleaned or None)
    if body.profile_learning is not None and body.profile_learning != a.profile_learning_enabled:
        a.profile_learning_enabled = body.profile_learning
        if not body.profile_learning:
            profile_signals.discard_pending(db, aid)
    db.commit()
    db.refresh(a)
    return AccountMeOut.from_model(a, db)


@router.get("/me/home-summary")
def get_home_summary(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> dict:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")

    now = datetime.now(UTC)
    today = now.date()
    today_start, tomorrow_start = _utc_day_window(today)
    week_start = _iso_monday(today)
    last_week_start = week_start - timedelta(days=7)
    week_start_dt = datetime.combine(week_start, datetime.min.time(), tzinfo=UTC)
    history_cutoff = now - timedelta(days=14)
    # Capture the PRIOR last_home_at before we touch it — that's the
    # value the "since last visit" delta should compare against.
    last_visit_at = a.last_home_at

    career_base = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.account_id == aid)
    ).scalar_one_or_none()
    cvs = db.execute(select(MasterCV).where(MasterCV.account_id == aid)).scalars().all()
    achievements_doc = db.execute(
        select(AchievementDoc).where(AchievementDoc.account_id == aid)
    ).scalar_one_or_none()
    positioning = db.execute(
        select(PositioningDoc).where(PositioningDoc.account_id == aid)
    ).scalar_one_or_none()
    # P1-13: this handler only needs three job aggregates — counting in SQL
    # avoids materialising every row's raw_text TEXT + three JSONB columns
    # just to add up integers. One grouped count feeds both jobs_by_tier
    # and pipeline_breakdown; top-fit titles get their own narrow
    # projection further down.
    tier_status_counts = db.execute(
        select(Job.tier, Job.status, func.count())
        .where(Job.account_id == aid)
        .group_by(Job.tier, Job.status)
    ).all()

    open_session = db.execute(
        select(CoachSession)
        .where(CoachSession.account_id == aid, CoachSession.status == "open")
        .order_by(CoachSession.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    # Bucket A A22 — total coach-session count powers the "first-coach-session"
    # nudge on Home. Counts ALL sessions (open, closed, abandoned) — once a
    # user has engaged the coach even briefly, the nudge is hidden.
    coach_sessions_count = db.execute(
        select(func.count(CoachSession.id)).where(CoachSession.account_id == aid)
    ).scalar() or 0

    # UX Batch D — the "your career model" strip on Home: the compounding
    # asset made visible (roles documented, achievements logged, assessments
    # taken, sessions held). Three cheap COUNTs — the fourth strip value,
    # coach_sessions, reuses the A22 count computed above. Assessments counts
    # distinct kinds so a retaken test doesn't inflate it (the uq constraint
    # already enforces one row per kind; the distinct is belt-and-suspenders).
    career_roles_count = db.execute(
        select(func.count(CareerRole.id)).where(CareerRole.account_id == aid)
    ).scalar() or 0
    achievements_count = db.execute(
        select(func.count(Achievement.id)).where(Achievement.account_id == aid)
    ).scalar() or 0
    assessments_count = db.execute(
        select(func.count(func.distinct(PersonalityResult.test_kind))).where(
            PersonalityResult.account_id == aid
        )
    ).scalar() or 0

    career_base_filled = bool(career_base and career_base.content_md.strip())
    cvs_with_content = sum(1 for c in cvs if c.content_md.strip())

    jobs_by_tier: dict[str, int] = {"a": 0, "b": 0, "c": 0}
    pipeline_breakdown: dict[str, int] = {"interview": 0, "applied": 0}
    for tier, status, n in tier_status_counts:
        t = (tier or "").lower()
        if t in jobs_by_tier:
            jobs_by_tier[t] += n
        if status in pipeline_breakdown:
            pipeline_breakdown[status] += n

    # ── Mood ────────────────────────────────────────────────────────────
    today_mood = db.execute(
        select(MoodLog)
        .where(
            MoodLog.account_id == aid,
            MoodLog.created_at >= today_start,
            MoodLog.created_at < tomorrow_start,
        )
        .order_by(MoodLog.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    history_rows = db.execute(
        select(MoodLog)
        .where(MoodLog.account_id == aid, MoodLog.created_at >= history_cutoff)
        .order_by(MoodLog.created_at.asc())
    ).scalars().all()
    # Collapse multiple same-day entries to the latest of that day; sort
    # ascending by date so the sparkline read path doesn't depend on the
    # query's order_by surviving a refactor.
    by_day: dict[str, int] = {}
    for m in history_rows:
        by_day[m.created_at.date().isoformat()] = m.score
    history_14d = [{"date": d, "score": s} for d, s in sorted(by_day.items())]

    # ── Wins this week (ISO Monday → now) ───────────────────────────────
    wins: list[dict] = []
    apps_week = db.execute(
        select(Job).where(
            Job.account_id == aid,
            Job.applied_at.is_not(None),
            Job.applied_at >= week_start_dt,
        ).order_by(Job.applied_at.desc())
    ).scalars().all()
    for j in apps_week:
        wins.append({
            "kind": "application",
            "label": f'Applied to {j.title or "role"} at {j.company or "company"}',
            "ts": j.applied_at.isoformat() if j.applied_at else "",
            "href": f"/jobs/{j.id}",
        })
    # Interview wins: query JobEvent rows where the user actually moved a
    # job INTO the "interview" status this week. Matches the help copy
    # ("jobs that moved into Interview this week") exactly. Filtering
    # server-side on payload_json->>'to' avoids pulling the full event
    # history into Python. Legacy jobs that transitioned to Interview
    # before status_change events were introduced (pre-0017) won't
    # surface — acceptable for a panel that only looks 7 days back.
    interview_event_rows = db.execute(
        select(JobEvent, Job)
        .join(Job, Job.id == JobEvent.job_id)
        .where(
            Job.account_id == aid,
            JobEvent.event_type == "status_change",
            JobEvent.payload_json["to"].astext == "interview",
            JobEvent.created_at >= week_start_dt,
        )
        .order_by(JobEvent.created_at.asc())
    ).all()
    # Dedupe by job_id — a job that bounced in/out of Interview this
    # week should appear once with its earliest transition timestamp,
    # not N times.
    seen_interview_jobs: set[UUID] = set()
    for ev, j in interview_event_rows:
        if j.id in seen_interview_jobs:
            continue
        seen_interview_jobs.add(j.id)
        wins.append({
            "kind": "interview",
            "label": f'Interview: {j.title or "role"} at {j.company or "company"}',
            "ts": ev.created_at.isoformat(),
            "href": f"/jobs/{j.id}",
        })
    new_ach_week = db.execute(
        select(Achievement).where(
            Achievement.account_id == aid,
            Achievement.created_at >= week_start_dt,
        ).order_by(Achievement.created_at.desc())
    ).scalars().all()
    for ach in new_ach_week:
        wins.append({
            "kind": "achievement",
            "label": f'Logged: {ach.title}',
            "ts": ach.created_at.isoformat() if ach.created_at else "",
            "href": "/strategy",
        })
    closed_sessions = db.execute(
        select(CoachSession).where(
            CoachSession.account_id == aid,
            CoachSession.status == "closed",
            CoachSession.updated_at >= week_start_dt,
        ).order_by(CoachSession.updated_at.desc())
    ).scalars().all()
    for cs in closed_sessions:
        wins.append({
            "kind": "coach_session_closed",
            "label": "Closed a coach session",
            "ts": cs.updated_at.isoformat() if cs.updated_at else "",
            "href": "/coach",
        })
    wins.sort(key=lambda w: w["ts"], reverse=True)
    wins = wins[:8]

    # ── Open loops (plan Step 1, 2026-09-06) ─────────────────────────────
    # Two lists Home shows between the hero and the progress strip, hidden
    # when both are empty. Commitments: the coach's own next-session
    # question ("you said you'd … — how did it go?") asked one screen
    # earlier; empty when consent is withdrawn (no coach writes from Home).
    # Outcomes: closed/offer jobs with no reason yet, last 30 days, max 5,
    # so it never becomes a permanent nag.
    open_commitments: list[dict] = []
    if a.coach_consent_at is not None:
        commitment_rows = db.execute(
            select(CoachCommitment)
            .where(
                CoachCommitment.account_id == aid,
                CoachCommitment.status == "open",
            )
            .order_by(CoachCommitment.created_at.desc())
            .limit(_OPEN_LOOP_MAX_COMMITMENTS)
        ).scalars().all()
        open_commitments = [
            {
                "id": str(c.id),
                "next_step": c.next_step,
                "due": c.due,
                "context": c.context,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in commitment_rows
        ]
    # `rejected_at` only dates a rejection; an offer's "since" is its last
    # update. A job that was rejected, then re-opened, then reached Offer
    # would otherwise carry a stale rejection date.
    since_col = func.coalesce(
        case((Job.status == "rejected", Job.rejected_at), else_=None), Job.updated_at
    )
    pending_rows = db.execute(
        select(Job.id, Job.title, Job.company, Job.status, since_col)
        .where(
            Job.account_id == aid,
            Job.status.in_(("rejected", "offer")),
            Job.outcome_reason.is_(None),
            since_col >= now - _OPEN_LOOP_WINDOW,
        )
        .order_by(since_col.desc())
        .limit(_OPEN_LOOP_MAX_OUTCOMES)
    ).all()
    prev_by_job: dict[UUID, str | None] = {}
    if pending_rows:
        event_rows = db.execute(
            select(JobEvent.job_id, JobEvent.payload_json)
            .where(
                JobEvent.job_id.in_([r[0] for r in pending_rows]),
                JobEvent.event_type == "status_change",
            )
            .order_by(JobEvent.created_at.desc())
        ).all()
        prev_by_job = _prev_status_by_job(event_rows)
    pending_outcomes = [
        {
            "id": str(jid),
            "title": title,
            "company": company,
            "status": status,
            "prev_status": prev_by_job.get(jid),
            "since": since.isoformat() if since else None,
        }
        for jid, title, company, status, since in pending_rows
    ]

    # ── Weekly reflection ───────────────────────────────────────────────
    current_refl = db.execute(
        select(WeeklyReflection).where(
            WeeklyReflection.account_id == aid,
            WeeklyReflection.week_start == week_start,
        )
    ).scalar_one_or_none()
    last_refl = db.execute(
        select(WeeklyReflection).where(
            WeeklyReflection.account_id == aid,
            WeeklyReflection.week_start == last_week_start,
        )
    ).scalar_one_or_none()

    # Advance last_home_at only when the previous load is older than the
    # debounce window. Rapid reloads keep the baseline pinned to the first
    # /home load of the sitting so deltas stay meaningful across them.
    if last_visit_at is None or (now - last_visit_at) >= _LAST_HOME_DEBOUNCE:
        a.last_home_at = now
        db.commit()

    # Stats-foot freshness metadata (sage redesign Home rebuild). Mirrors
    # the bundle mock's per-stat subtext lines. Returned as raw strings /
    # ISO timestamps; frontend handles display formatting + i18n.
    positioning_variant_names = [c.title for c in cvs if c.content_md.strip() and c.title][:3]
    # pipeline_breakdown is built alongside jobs_by_tier above (one grouped
    # count). Top-fit titles: narrow projection, same ordering + falsy-title
    # filter the old in-memory pass applied. title is NOT NULL in the
    # schema; the isnot(None) guard keeps the falsy-filter semantics even
    # if a migration ever relaxes that.
    top_fit_role_names = list(
        db.execute(
            select(Job.title)
            .where(
                Job.account_id == aid,
                func.lower(func.coalesce(Job.tier, "")) == "a",
                Job.title != "",
                Job.title.isnot(None),
            )
            .order_by(Job.created_at.desc())
            .limit(4)
        ).scalars()
    )

    return {
        "career_base_filled": career_base_filled,
        "career_base_last_edited_at": (
            career_base.updated_at.isoformat() if career_base and career_base.updated_at else None
        ),
        "strategy_counts": {
            "cvs": cvs_with_content,
            "achievements": 1 if (achievements_doc and achievements_doc.content_md.strip()) else 0,
            "positioning": 1 if (positioning and positioning.content_md.strip()) else 0,
        },
        "positioning_variant_names": positioning_variant_names,
        "pipeline_breakdown": pipeline_breakdown,
        "top_fit_role_names": top_fit_role_names,
        "open_coach_session_id": str(open_session.id) if open_session else None,
        "coach_sessions_count": coach_sessions_count,
        "career_model": {
            "roles": career_roles_count,
            "achievements": achievements_count,
            "assessments": assessments_count,
            "coach_sessions": coach_sessions_count,
        },
        "jobs_by_tier": jobs_by_tier,
        "mood": {
            "today": (
                {
                    "score": today_mood.score,
                    "note": today_mood.note,
                    "logged_at": today_mood.created_at.isoformat(),
                }
                if today_mood
                else None
            ),
            "history_14d": history_14d,
        },
        "wins_this_week": wins,
        "weekly_reflection": {
            "current_week_start": week_start.isoformat(),
            "current_content": current_refl.content if current_refl else None,
            "last_week_content": last_refl.content if last_refl else None,
        },
        "open_commitments": open_commitments,
        "pending_outcomes": pending_outcomes,
        # Rule-based actions from the board, computed now (services/next_steps.py).
        "next_steps": next_steps.compute(db, aid, paid=not is_free(a), now=now),
        # Paid/comp 30-day allowance (0283): sent only once it is running low,
        # so Home never shows a usage meter (docs/31: allowance, not credits).
        "ai_allowance": _allowance_notice(db, a, now),
    }


def _allowance_notice(db: Session, acct: Account, now: datetime) -> dict | None:
    from app.services import budget

    st = budget.allowance_status(db, acct, now)
    if not st or not st["running_low"]:
        return None
    return {"reached": st["reached"], "renews_at": st["renews_at"].isoformat()}


class MoodLogIn(BaseModel):
    score: int = Field(ge=1, le=5)
    note: str | None = Field(default=None, max_length=200)


@router.post("/me/mood-consent", response_model=AccountMeOut)
def grant_mood_consent(
    request: Request,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AccountMeOut:
    """GDPR Art. 9(2)(a) explicit consent for mood-tracking (docs/18-dpia-draft.md
    risk 2) — distinct from the informational disclosure panel in MoodCheckIn.tsx.
    Idempotent: re-granting when already consented just refreshes the timestamp."""
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    a.mood_tracking_consent_at = datetime.now(UTC)
    _emit_auth_event(db, account_id=aid, event_type="mood_consent_granted", request=request)
    db.commit()
    db.refresh(a)
    return AccountMeOut.from_model(a, db)


@router.delete("/me/mood-consent", status_code=204)
def revoke_mood_consent(
    request: Request,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Response:
    """Withdrawal must be as easy as granting (GDPR Art. 7(3)) — a plain DELETE,
    no confirmation dialog required beyond the Settings toggle itself. Existing
    mood_logs rows are NOT deleted (that's a separate retention/deletion
    question, not part of consent withdrawal) — only future logging is blocked
    until consent is granted again."""
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    if a.mood_tracking_consent_at is not None:
        a.mood_tracking_consent_at = None
        _emit_auth_event(db, account_id=aid, event_type="mood_consent_revoked", request=request)
        db.commit()
    return Response(status_code=204)


@router.post("/me/coach-consent", response_model=AccountMeOut)
def grant_coach_consent(
    request: Request,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AccountMeOut:
    """GDPR Art. 9(2)(a) explicit consent for the coach (docs/18-dpia-draft.md
    risks 2b + 2c, migration 0200). Covers the distress classifier in
    `agents/safety.py` AND the stored transcript in `coach_sessions.messages`
    — one consent, because they are one Art. 9 problem. Idempotent: re-granting
    when already consented just refreshes the timestamp, matching
    grant_mood_consent."""
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    a.coach_consent_at = datetime.now(UTC)
    _emit_auth_event(db, account_id=aid, event_type="coach_consent_granted", request=request)
    db.commit()
    db.refresh(a)
    return AccountMeOut.from_model(a, db)


@router.delete("/me/coach-consent", status_code=204)
def revoke_coach_consent(
    request: Request,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> Response:
    """Withdrawal must be as easy as granting (GDPR Art. 7(3)) — a plain DELETE.

    Existing `coach_sessions` rows are NOT deleted. Withdrawing consent stops
    future processing; it is not an erasure request, and conflating the two
    would destroy the user's coaching history on what is meant to be a
    reversible toggle. Art. 17 erasure remains available separately, and the
    transcripts age out on their own via `services/retention.py`.

    What withdrawal removes is the coach, not the product: Career Base, master
    CVs, job-fit assessment, achievements, documents and psychometrics are all
    untouched. That is deliberate and load-bearing — it is what the
    free-consent argument rests on (EDPB 05/2020 paras 46-49). Read the
    migration 0200 docstring before widening this."""
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    if a.coach_consent_at is not None:
        a.coach_consent_at = None
        _emit_auth_event(db, account_id=aid, event_type="coach_consent_revoked", request=request)
        db.commit()
    return Response(status_code=204)


@router.post("/me/mood")
def post_mood(
    body: MoodLogIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    if a.mood_tracking_consent_at is None:
        raise HTTPException(status_code=403, detail="mood_consent_required")
    today = datetime.now(UTC).date()
    today_start, tomorrow_start = _utc_day_window(today)
    existing = db.execute(
        select(MoodLog)
        .where(
            MoodLog.account_id == aid,
            MoodLog.created_at >= today_start,
            MoodLog.created_at < tomorrow_start,
        )
        .order_by(MoodLog.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if existing is not None:
        existing.score = body.score
        existing.note = body.note
        row = existing
    else:
        row = MoodLog(account_id=aid, score=body.score, note=body.note)
        db.add(row)
    db.commit()
    db.refresh(row)
    if body.note:
        matched = injection_filter.scan(body.note)
        if matched:
            injection_filter.flag(db, aid, "POST /accounts/me/mood", "note", body.note, matched)
    return {
        "score": row.score,
        "note": row.note,
        "logged_at": row.created_at.isoformat(),
    }


class WeeklyReflectionIn(BaseModel):
    content: str = Field(min_length=1, max_length=1000)


@router.post("/me/weekly-reflection")
def post_weekly_reflection(
    body: WeeklyReflectionIn,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> dict:
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    week_start = _iso_monday(datetime.now(UTC).date())
    existing = db.execute(
        select(WeeklyReflection).where(
            WeeklyReflection.account_id == aid,
            WeeklyReflection.week_start == week_start,
        )
    ).scalar_one_or_none()
    content = body.content.strip()
    if existing is not None:
        existing.content = content
        row = existing
    else:
        row = WeeklyReflection(account_id=aid, week_start=week_start, content=content)
        db.add(row)
    db.commit()
    db.refresh(row)
    matched = injection_filter.scan(content)
    if matched:
        injection_filter.flag(
            db, aid, "POST /accounts/me/weekly-reflection", "content", content, matched
        )
    return {
        "week_start": row.week_start.isoformat(),
        "content": row.content,
    }


def _is_secure(request: Request) -> bool:
    fwd = request.headers.get("x-forwarded-proto", "").lower()
    if fwd:
        return fwd == "https"
    return request.url.scheme == "https"


class SeedFromCVBody(BaseModel):
    # 100k-char ceiling — a CV pasted as plain text caps at roughly 4-6
    # pages, which is 30-40k chars; 100k is the safety ceiling for unusually
    # long academic CVs without leaving the door open for arbitrary blobs.
    # Pre-launch security audit P0 #10.
    raw_cv_text: str = Field(min_length=50, max_length=100_000)


@router.post("/me/seed-from-cv")
def seed_from_cv(
    body: SeedFromCVBody,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    db: Session = Depends(get_db),
) -> dict:
    """Split a pasted CV into up to 3 master variants. Called from onboarding."""
    from app.agents import LLM_USER_FACING_ERROR, LLMError, cv_splitter
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    rate_limit.check(aid)
    # Bucket B B6 — per-account hour cap on top of the per-minute global cap.
    rate_limit.check_keyed("heavy_llm", str(aid), max_calls=30, window_seconds=3600)
    try:
        variants = cv_splitter.split_cv_into_variants(db, aid, body.raw_cv_text)
    except LLMError as e:
        log.warning("CV split failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e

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

    # Pre-clear stale slots beyond what the splitter returned. The splitter
    # ranges 1-3 variants (modal=1 since cv_splitter v2, migration 0071); on
    # re-runs against an account that already had a prior 3-variant split,
    # the zip above only touches the slots the new shorter variant list
    # covers — leaving stale v1-era content in slot_2 / slot_3. Reset those
    # uncovered slots to the same default-empty state `seed_account_defaults`
    # creates for first-time signup, so re-onboarding is row-level idempotent
    # against the v2 reduced-cardinality output. See postmortem 2026-05-20
    # (commit 4ac919b) S3.
    for slot in CV_SLOTS[len(variants):]:
        row = db.execute(
            select(MasterCV).where(MasterCV.account_id == aid, MasterCV.variant == slot)
        ).scalar_one_or_none()
        if row:
            row.title = DEFAULT_CV_TITLES[slot]
            row.content_md = ""
        else:
            db.add(
                MasterCV(
                    account_id=aid,
                    variant=slot,
                    title=DEFAULT_CV_TITLES[slot],
                    content_md="",
                )
            )

    db.commit()
    return {"ok": True, "filled_slots": filled}


class ClassifyIntentBody(BaseModel):
    answer: str = Field(min_length=1, max_length=2000)


@router.post("/me/classify-intent")
def classify_intent(
    body: ClassifyIntentBody,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    db: Session = Depends(get_db),
) -> dict:
    from app.agents import classifier
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    # Bucket B B6 — per-account hour cap. Haiku is cheap but a tight loop
    # of classify-intent could still rack up; same cap as the heavier endpoints
    # so a single attacker can't pick the cheapest one to burn budget through.
    rate_limit.check_keyed("heavy_llm", str(aid), max_calls=30, window_seconds=3600)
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

    # B18 funnel event — fires on the moment the user commits to an intent path.
    # Symmetric across Optimizer and Searcher; called "onboarding_complete" rather
    # than "intent_set" because this is the earliest defensible "committed" signal
    # for the funnel and matches the audit naming in docs/15-uat-readiness-assessment.md.
    from app.services.analytics import track
    track(
        "onboarding_completed",
        account_id=aid,
        properties={"intent_path": body.path},
    )

    return AccountMeOut.from_model(a, db)


def _cols(obj: object, *names: str) -> dict:
    return {n: getattr(obj, n) for n in names}


def _all(db: Session, stmt) -> list:
    return list(db.execute(stmt).scalars().all())


def _export_extra(db: Session, aid: UUID, jobs: list) -> dict:
    """Tables added to the export in v8 (2026-12-05). Every model with an
    ``account_id`` is either exported here / above or listed with a reason in
    tests/api/test_account_export_coverage.py."""
    sessions = _all(
        db,
        select(CoachSession).where(CoachSession.account_id == aid)
        .order_by(CoachSession.created_at),
    )
    mocks = _all(
        db,
        select(MockInterviewSession).where(MockInterviewSession.account_id == aid)
        .order_by(MockInterviewSession.created_at),
    )
    turns_by_session: dict = {}
    if mocks:
        for t in _all(
            db,
            select(MockInterviewTurn)
            .where(MockInterviewTurn.session_id.in_([m.id for m in mocks]))
            .order_by(MockInterviewTurn.idx),
        ):
            turns_by_session.setdefault(t.session_id, []).append(t)
    job_events: dict = {}
    if jobs:
        for e in _all(
            db,
            select(JobEvent).where(JobEvent.job_id.in_([j.id for j in jobs]))
            .order_by(JobEvent.created_at),
        ):
            job_events.setdefault(e.job_id, []).append(
                _cols(e, "event_type", "payload_json", "created_at")
            )
    linkedin_profile = db.execute(
        select(LinkedInProfile).where(LinkedInProfile.account_id == aid)
    ).scalar_one_or_none()
    brief = db.execute(
        select(CareerBrief).where(CareerBrief.account_id == aid)
    ).scalar_one_or_none()

    return {
        "_job_events": job_events,
        "coach_sessions": [
            _cols(
                s, "id", "title", "context", "phase", "status", "tone", "messages",
                "focus_notes", "synthesis", "synthesis_kind", "created_at", "updated_at",
            )
            for s in sessions
        ],
        "coach_memory_digests": [
            _cols(m, "context", "digest_md", "updated_at")
            for m in _all(db, select(CoachMemory).where(CoachMemory.account_id == aid))
        ],
        "coach_proposals": [
            _cols(
                p, "coach_session_id", "target_table", "field", "intent", "proposed_value",
                "previous_value", "rationale", "status", "created_at", "resolved_at",
            )
            for p in _all(
                db,
                select(CoachExtractionProposal)
                .where(CoachExtractionProposal.account_id == aid)
                .order_by(CoachExtractionProposal.created_at),
            )
        ],
        "mood_logs": [
            _cols(m, "score", "note", "created_at")
            for m in _all(
                db, select(MoodLog).where(MoodLog.account_id == aid).order_by(MoodLog.created_at)
            )
        ],
        "weekly_reflections": [
            _cols(r, "week_start", "content", "created_at")
            for r in _all(
                db,
                select(WeeklyReflection).where(WeeklyReflection.account_id == aid)
                .order_by(WeeklyReflection.week_start),
            )
        ],
        "mock_interviews": [
            {
                **_cols(m, "job_id", "status", "language", "created_at", "completed_at"),
                "turns": [
                    _cols(t, "idx", "question", "answer", "feedback_json", "score", "created_at")
                    for t in turns_by_session.get(m.id, [])
                ],
            }
            for m in mocks
        ],
        "linkedin_profile": (
            _cols(linkedin_profile, "headline", "about", "top_skills", "featured_md", "updated_at")
            if linkedin_profile else None
        ),
        "career_brief": (
            _cols(brief, "content_md", "composed_at") if brief else None
        ),
        "career_roles": [
            _cols(
                r, "id", "company", "title", "start_date", "end_date", "location",
                "employment_type", "summary", "summary_bullets", "created_at", "updated_at",
            )
            for r in _all(
                db,
                select(CareerRole).where(CareerRole.account_id == aid)
                .order_by(CareerRole.start_date),
            )
        ],
        "achievement_items": [
            _cols(a, "role_id", "title", "context", "metric", "skills", "created_at")
            for a in _all(
                db,
                select(Achievement).where(Achievement.account_id == aid)
                .order_by(Achievement.created_at),
            )
        ],
        "feedback": [
            _cols(f, "kind", "text", "url", "contact_email", "created_at")
            for f in _all(
                db, select(Feedback).where(Feedback.account_id == aid)
                .order_by(Feedback.created_at)
            )
        ],
        # Actions a human coach set for this account, with the client's notes.
        "practice_actions": [
            _cols(a, "text", "due_date", "status", "client_note", "created_at", "resolved_at")
            for a in _all(
                db,
                select(PractitionerAction).where(PractitionerAction.client_account_id == aid)
                .order_by(PractitionerAction.created_at),
            )
        ],
        "pay_survey": [
            _cols(
                p, "trigger_kind", "answer", "price_eur_month", "comment",
                "wants_job_matches", "created_at",
            )
            for p in _all(
                db, select(PaySurveyResponse).where(PaySurveyResponse.account_id == aid)
            )
        ],
        "withdrawal_requests": [
            _cols(
                w, "consumer_name", "plan_tier", "contract_started_at", "submitted_at",
                "receipt_sent_at", "cancelled_at", "refunded_at",
            )
            for w in _all(
                db, select(WithdrawalRequest).where(WithdrawalRequest.account_id == aid)
            )
        ],
    }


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
    from app.models.capture import ExternalTestResult, UserNote

    user_notes = (
        db.execute(
            select(UserNote).where(UserNote.account_id == aid).order_by(UserNote.created_at)
        )
        .scalars()
        .all()
    )
    other_tests = (
        db.execute(
            select(ExternalTestResult)
            .where(ExternalTestResult.account_id == aid)
            .order_by(ExternalTestResult.created_at)
        )
        .scalars()
        .all()
    )
    education = (
        db.execute(
            select(Education).where(Education.account_id == aid).order_by(Education.end_date)
        )
        .scalars()
        .all()
    )
    credentials = (
        db.execute(
            select(Credential).where(Credential.account_id == aid).order_by(Credential.issue_date)
        )
        .scalars()
        .all()
    )
    volunteering = (
        db.execute(
            select(Volunteering)
            .where(Volunteering.account_id == aid)
            .order_by(Volunteering.end_date)
        )
        .scalars()
        .all()
    )
    publications = (
        db.execute(
            select(Publication).where(Publication.account_id == aid).order_by(Publication.year)
        )
        .scalars()
        .all()
    )
    patents = (
        db.execute(select(Patent).where(Patent.account_id == aid).order_by(Patent.filing_date))
        .scalars()
        .all()
    )
    interests = (
        db.execute(
            select(Interest).where(Interest.account_id == aid).order_by(Interest.created_at)
        )
        .scalars()
        .all()
    )
    jobs = (
        db.execute(select(Job).where(Job.account_id == aid).order_by(Job.created_at))
        .scalars()
        .all()
    )
    # Plan Step 2 (2026-09-06): continuity is the moat, not the text — memory
    # entries and commitments are the user's (Art. 20), and the June review
    # flagged their absence from the export as a liability at paid launch.
    memory_entries = (
        db.execute(
            select(CoachMemoryEntry)
            .where(CoachMemoryEntry.account_id == aid)
            .order_by(CoachMemoryEntry.context, CoachMemoryEntry.created_at, CoachMemoryEntry.id)
        )
        .scalars()
        .all()
    )
    commitments = (
        db.execute(
            select(CoachCommitment)
            .where(CoachCommitment.account_id == aid)
            .order_by(CoachCommitment.created_at)
        )
        .scalars()
        .all()
    )

    signals = (
        db.execute(
            select(ProfileSignal)
            .where(ProfileSignal.account_id == aid)
            .order_by(ProfileSignal.created_at, ProfileSignal.id)
        )
        .scalars()
        .all()
    )

    preferences = (
        db.execute(
            select(ProfilePreference)
            .where(ProfilePreference.account_id == aid)
            .order_by(ProfilePreference.created_at, ProfilePreference.id)
        )
        .scalars()
        .all()
    )

    extra = _export_extra(db, aid, jobs)
    extra_job_events = extra.pop("_job_events")

    data = {
        # v3: + coach_memory, + coach_commitments (2026-09-06)
        # v4: + coach_sharing (2026-11-14) — who you share with and what
        # v5: + coach_memory observed_at / valid_until (2026-12-05, 0225)
        # v6: + profile_signals, + account.profile_learning (2026-12-05, 0226)
        # v7: + profile_preferences (2026-12-05, 0227)
        # v8: + coach_sessions, mood_logs, weekly_reflections, mock_interviews,
        #     linkedin_profile, career_brief, career_roles, achievement_items,
        #     coach_memory_digests, coach_proposals, feedback, practice_actions,
        #     pay_survey, withdrawal_requests; jobs + cover letter, provenance,
        #     placements, events (2026-12-05 bug hunt: Art. 15/20 gaps)
        # v9: + notes, other_test_results (2026-12-11, 0291)
        "schema_version": 9,
        "exported_at": datetime.now(UTC).isoformat(),
        "note": (
            "Tailored CV PDFs are derived artefacts and not included; the markdown source "
            "is preserved in each job entry."
        ),
        "account": {
            "id": a.id, "email": a.email, "name": a.name,
            "first_name": a.first_name, "last_name": a.last_name,
            "phone": a.phone, "location": a.location,
            "linkedin_url": a.linkedin_url, "website": a.website,
            "intent_answer": a.intent_answer, "intent_path": a.intent_path,
            "interface_language": a.interface_language, "cv_language": a.cv_language,
            "profile_learning": a.profile_learning_enabled,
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
        # v9: + notes, other_test_results (2026-12-11, 0291 capture layer)
        "notes": [
            {
                "id": n.id, "job_id": n.job_id, "body": n.body, "source": n.source,
                "client_name": n.client_name, "created_at": n.created_at,
                "updated_at": n.updated_at,
            }
            for n in user_notes
        ],
        "other_test_results": [
            {
                "test_name": r.test_name, "provider": r.provider, "taken_on": r.taken_on,
                "summary": r.summary, "scores": r.scores, "source": r.source,
                "client_name": r.client_name, "created_at": r.created_at,
            }
            for r in other_tests
        ],
        "education": [
            {
                "institution": e.institution, "degree": e.degree,
                "field_of_study": e.field_of_study, "start_date": e.start_date,
                "end_date": e.end_date, "location": e.location,
                "grade": e.grade, "notes": e.notes,
            }
            for e in education
        ],
        "volunteering": [
            {
                "organization": v.organization, "role": v.role,
                "start_date": v.start_date, "end_date": v.end_date,
                "location": v.location, "description": v.description,
            }
            for v in volunteering
        ],
        "publications": [
            {
                "title": p.title, "authors": p.authors, "venue": p.venue,
                "year": p.year, "url": p.url, "notes": p.notes,
            }
            for p in publications
        ],
        "patents": [
            {
                "title": p.title, "inventors": p.inventors,
                "patent_number": p.patent_number, "status": p.status,
                "filing_date": p.filing_date, "grant_date": p.grant_date,
                "url": p.url, "notes": p.notes,
            }
            for p in patents
        ],
        "credentials": [
            {
                "kind": c.kind, "name": c.name, "issuer": c.issuer,
                "issue_date": c.issue_date, "expiry_date": c.expiry_date,
                "credential_id": c.credential_id, "url": c.url,
            }
            for c in credentials
        ],
        "interests": [{"text": i.text} for i in interests],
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
                "rejected_at": j.rejected_at,
                "outcome_reason": j.outcome_reason, "pass_driver": j.pass_driver,
                "outcome_note": j.outcome_note, "outcome_recorded_at": j.outcome_recorded_at,
                "cover_letter_md": j.cover_letter_md,
                "cover_letter_language": j.cover_letter_language,
                "cv_provenance": j.cv_provenance, "role_placements": j.role_placements,
                "events": extra_job_events.get(j.id, []),
            }
            for j in jobs
        ],
        "coach_memory": [
            {
                "context": m.context, "text": m.text, "pinned": m.pinned,
                "created_at": m.created_at, "updated_at": m.updated_at,
                "observed_at": m.observed_at, "valid_until": m.valid_until,
            }
            for m in memory_entries
        ],
        "coach_commitments": [
            {
                "context": c.context, "next_step": c.next_step, "due": c.due,
                "obstacle": c.obstacle, "accountability": c.accountability,
                "status": c.status, "review_kind": c.review_kind, "review_note": c.review_note,
                "created_at": c.created_at, "resolved_at": c.resolved_at,
            }
            for c in commitments
        ],
        # Cross-tab learning ledger (0226): what other tabs recorded for the
        # nightly pass, and whether it has been folded in yet.
        "profile_signals": [
            {
                "source": sg.source, "kind": sg.kind, "payload": sg.payload,
                "created_at": sg.created_at, "consumed_at": sg.consumed_at,
            }
            for sg in signals
        ],
        # Preferences layer (0227): confirmed ones reach every agent.
        "profile_preferences": [
            {
                "text": pf.text, "status": pf.status, "origin": pf.origin,
                "evidence": pf.evidence, "rationale": pf.rationale,
                "created_at": pf.created_at, "resolved_at": pf.resolved_at,
            }
            for pf in preferences
        ],
        # Human coaches this account shares with (or has been invited by),
        # and exactly which scopes are on. Art. 15(1)(c): the recipients of
        # the data are part of what the data subject is entitled to see.
        "coach_sharing": [
            {
                "coach_name": (
                    " ".join(p for p in (coach.first_name, coach.last_name) if p)
                    or coach.name or coach.email
                ),
                "coach_email": coach.email,
                "status": link.status,
                "share_profile": link.share_profile,
                "share_strategy": link.share_strategy,
                "share_search": link.share_search,
                "invited_at": link.invited_at, "responded_at": link.responded_at,
            }
            for link, coach in practice.links_for_client(db, a)
        ],
        **extra,
    }

    content = json.dumps(data, default=_json_serial, indent=2, ensure_ascii=False)
    slug = re.sub(r"[^\w\-]", "_", (a.name or a.email.split("@")[0]).lower())
    date_str = datetime.now(UTC).strftime("%Y-%m-%d")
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
    if a.is_demo:
        # Sample accounts come and go with "Reset demo data" on /admin/demo.
        raise HTTPException(
            status_code=403,
            detail={"code": "demo_account", "message": "Not available in demo mode."},
        )
    if body.confirm_email.strip().lower() != a.email.lower():
        raise HTTPException(status_code=400, detail="Confirmation email does not match")

    # Stripe BEFORE the row, and a hard stop if it fails. `stripe_customer_id`
    # lives on the row about to be deleted and is the ONLY join from a Stripe
    # event back to this account (`billing._account_for_customer`), so deleting
    # the row first would strand any live subscription: it would keep charging
    # the card with nothing left to reconcile it against, and the Stripe
    # customer — which holds the email — would survive an Art. 17 erasure.
    # No-ops for every account that never reached checkout, which is all of
    # them while `SHOW_PRICES` is false.
    try:
        outcome = billing.close_customer(a)
    except billing.BillingNotConfigured as e:
        log.error("delete: account=%s has a stripe customer but billing is unconfigured", aid)
        raise HTTPException(
            status_code=503, detail="Cannot close billing right now. Please try again."
        ) from e
    except Exception as e:
        log.exception("delete: could not close stripe customer for account=%s", aid)
        raise HTTPException(
            status_code=503, detail="Cannot close billing right now. Please try again."
        ) from e
    if outcome != "no-customer":
        log.info("delete: stripe close for account=%s -> %s", aid, outcome)

    # GDPR Art. 17: `access_requests` has NO foreign key to accounts — the
    # submitter is unauthenticated and usually has no account — so the
    # cascade cannot reach it. Someone who filled in a lead form and later
    # signed up with the same address would have their name, email and
    # message survive an erasure that told them everything was gone.
    # Matched on email because that is the only join that exists.
    stale_leads = (
        db.execute(select(AccessRequest).where(AccessRequest.email == a.email))
        .scalars()
        .all()
    )
    for lead in stale_leads:
        db.delete(lead)
    if stale_leads:
        log.info(
            "delete: purged %d access_request row(s) for account=%s",
            len(stale_leads),
            aid,
        )

    # Coach invitations still addressed only by email have no FK either
    # (accepted links cascade with the account).
    practice.purge_for_email(db, a.email)

    # GDPR Art. 17: injection-filter flags outlive the account on purpose
    # (audit trail), but the user's own text in `raw_value` must not.
    injection_filter.erase_for_account(db, aid)

    db.delete(a)
    db.commit()

    # GDPR erasure: clear every rendered artefact for this account in one
    # prefix delete (keys are `{account_id}/…`). Mirrors admin.py's hard delete.
    get_storage().delete_prefix(f"{aid}/")
    response.delete_cookie(
        key=COOKIE_NAME,
        httponly=True,
        secure=_is_secure(request),
        samesite="lax",
        domain=settings.cookie_domain,
    )
