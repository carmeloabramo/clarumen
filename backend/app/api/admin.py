import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select, text
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_admin_profile
from app.db import get_db
from app.models.account import Account
from app.models.coach_session import CoachSession
from app.models.event import Event
from app.models.feedback import Feedback
from app.models.job import Job
from app.models.profile import Profile
from app.models.platform import PlatformConfig
from app.models.strategy import (
    AchievementDoc,
    CareerBaseDoc,
    LinkedInDoc,
    MasterCV,
    PersonalityResult,
    PositioningDoc,
    PromptTemplate,
    PromptTemplateVersion,
)
from app.models.usage import LLMUsage

router = APIRouter(prefix="/admin", tags=["admin"])


# ── Prompts ──────────────────────────────────────────────────────────────────


class PromptOut(BaseModel):
    kind: str
    content: str
    version: int
    updated_at: datetime


class PromptUpdate(BaseModel):
    content: str


class PromptVersionOut(BaseModel):
    version: int
    content: str
    created_at: datetime
    created_by_account_id: UUID | None


def _archive_current(db: Session, row: PromptTemplate, account_id: UUID | None) -> None:
    db.add(
        PromptTemplateVersion(
            template_id=row.id,
            kind=row.kind,
            version=row.version,
            content=row.content,
            created_by_account_id=account_id,
        )
    )


@router.get("/prompts", response_model=list[PromptOut])
def list_prompts(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> list[PromptOut]:
    rows = db.execute(select(PromptTemplate).order_by(PromptTemplate.kind)).scalars().all()
    return [
        PromptOut(kind=r.kind, content=r.content, version=r.version, updated_at=r.updated_at)
        for r in rows
    ]


@router.put("/prompts/{kind}", response_model=PromptOut)
def upsert_prompt(
    kind: str,
    body: PromptUpdate,
    admin: Profile = Depends(require_admin_profile),
    db: Session = Depends(get_db),
) -> PromptOut:
    from app.agents import _PROMPT_CACHE
    row = db.execute(select(PromptTemplate).where(PromptTemplate.kind == kind)).scalar_one_or_none()
    if row:
        if row.content != body.content:
            _archive_current(db, row, admin.account_id)
            row.content = body.content
            row.version += 1
    else:
        row = PromptTemplate(kind=kind, content=body.content, version=1)
        db.add(row)
    db.commit()
    db.refresh(row)
    _PROMPT_CACHE.pop(kind, None)
    return PromptOut(kind=row.kind, content=row.content, version=row.version, updated_at=row.updated_at)


@router.get("/prompts/{kind}/versions", response_model=list[PromptVersionOut])
def list_prompt_versions(
    kind: str,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[PromptVersionOut]:
    row = db.execute(select(PromptTemplate).where(PromptTemplate.kind == kind)).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Prompt not found")
    versions = db.execute(
        select(PromptTemplateVersion)
        .where(PromptTemplateVersion.template_id == row.id)
        .order_by(PromptTemplateVersion.version.desc())
    ).scalars().all()
    return [
        PromptVersionOut(
            version=v.version,
            content=v.content,
            created_at=v.created_at,
            created_by_account_id=v.created_by_account_id,
        )
        for v in versions
    ]


@router.post("/prompts/{kind}/revert/{version}", response_model=PromptOut)
def revert_prompt(
    kind: str,
    version: int,
    admin: Profile = Depends(require_admin_profile),
    db: Session = Depends(get_db),
) -> PromptOut:
    from app.agents import _PROMPT_CACHE
    row = db.execute(select(PromptTemplate).where(PromptTemplate.kind == kind)).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Prompt not found")
    target = db.execute(
        select(PromptTemplateVersion).where(
            PromptTemplateVersion.template_id == row.id,
            PromptTemplateVersion.version == version,
        )
    ).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Version not found")
    if target.content == row.content:
        return PromptOut(kind=row.kind, content=row.content, version=row.version, updated_at=row.updated_at)
    _archive_current(db, row, admin.account_id)
    row.content = target.content
    row.version += 1
    db.commit()
    db.refresh(row)
    _PROMPT_CACHE.pop(kind, None)
    return PromptOut(kind=row.kind, content=row.content, version=row.version, updated_at=row.updated_at)


# ── Profiles ─────────────────────────────────────────────────────────────────


class AdminProfileOut(BaseModel):
    id: UUID
    name: str
    avatar: str
    is_admin: bool
    subscription_status: str
    created_at: datetime
    account_id: UUID | None = None
    account_email: str | None = None
    llm_calls_30d: int = 0
    llm_cost_cents_30d: int = 0
    jobs_total: int = 0
    last_active_at: datetime | None = None


class AccountDeletePreview(BaseModel):
    account_id: UUID
    email: str
    profiles: int
    jobs: int
    coach_sessions: int
    feedback: int
    llm_calls: int


class AdminProfileUpdate(BaseModel):
    is_admin: bool | None = None
    subscription_status: str | None = Field(default=None, pattern="^(active|inactive)$")


@router.get("/profiles", response_model=list[AdminProfileOut])
def list_profiles(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> list[AdminProfileOut]:
    profiles = db.execute(select(Profile).order_by(Profile.created_at)).scalars().all()
    account_ids = {p.account_id for p in profiles if p.account_id}
    emails: dict[UUID, str] = {}
    if account_ids:
        emails = dict(
            db.execute(select(Account.id, Account.email).where(Account.id.in_(account_ids))).all()
        )

    since = datetime.now(timezone.utc) - timedelta(days=30)
    usage_30d: dict[UUID, tuple[int, int]] = {
        pid: (calls, cost)
        for pid, calls, cost in db.execute(
            select(
                LLMUsage.profile_id,
                func.count().label("calls"),
                func.coalesce(func.sum(LLMUsage.cost_cents), 0).label("cost"),
            )
            .where(LLMUsage.created_at >= since)
            .group_by(LLMUsage.profile_id)
        ).all()
    }
    jobs_totals: dict[UUID, int] = dict(
        db.execute(select(Job.profile_id, func.count()).group_by(Job.profile_id)).all()
    )
    last_active: dict[UUID, datetime] = dict(
        db.execute(
            select(LLMUsage.profile_id, func.max(LLMUsage.created_at))
            .group_by(LLMUsage.profile_id)
        ).all()
    )

    return [
        AdminProfileOut(
            id=p.id, name=p.name, avatar=p.avatar,
            is_admin=p.is_admin, subscription_status=p.subscription_status,
            created_at=p.created_at,
            account_id=p.account_id,
            account_email=emails.get(p.account_id) if p.account_id else None,
            llm_calls_30d=usage_30d.get(p.id, (0, 0))[0],
            llm_cost_cents_30d=usage_30d.get(p.id, (0, 0))[1],
            jobs_total=jobs_totals.get(p.id, 0),
            last_active_at=last_active.get(p.id),
        )
        for p in profiles
    ]


@router.patch("/profiles/{profile_id}", response_model=AdminProfileOut)
def update_profile(
    profile_id: UUID,
    body: AdminProfileUpdate,
    admin_pid: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminProfileOut:
    p = db.get(Profile, profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Profile not found")
    if body.is_admin is False and profile_id == admin_pid:
        raise HTTPException(status_code=400, detail="Cannot remove admin from your own profile")
    if body.is_admin is not None:
        p.is_admin = body.is_admin
    if body.subscription_status is not None:
        p.subscription_status = body.subscription_status
    db.commit()
    db.refresh(p)
    return AdminProfileOut(
        id=p.id, name=p.name, avatar=p.avatar,
        is_admin=p.is_admin, subscription_status=p.subscription_status,
        created_at=p.created_at,
    )


# ── Accounts ─────────────────────────────────────────────────────────────────


@router.get("/accounts/{account_id}/delete-preview", response_model=AccountDeletePreview)
def preview_account_deletion(
    account_id: UUID,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AccountDeletePreview:
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    profile_ids = list(
        db.execute(select(Profile.id).where(Profile.account_id == account_id)).scalars().all()
    )
    if profile_ids:
        jobs = db.execute(select(func.count()).select_from(Job).where(Job.profile_id.in_(profile_ids))).scalar() or 0
        coach = db.execute(
            select(func.count()).select_from(CoachSession).where(CoachSession.profile_id.in_(profile_ids))
        ).scalar() or 0
        llm_calls = db.execute(
            select(func.count()).select_from(LLMUsage).where(LLMUsage.profile_id.in_(profile_ids))
        ).scalar() or 0
    else:
        jobs = coach = llm_calls = 0

    feedback_count = db.execute(
        select(func.count()).select_from(Feedback).where(Feedback.account_id == account_id)
    ).scalar() or 0

    return AccountDeletePreview(
        account_id=account_id,
        email=account.email,
        profiles=len(profile_ids),
        jobs=jobs,
        coach_sessions=coach,
        feedback=feedback_count,
        llm_calls=llm_calls,
    )


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(
    account_id: UUID,
    admin: Profile = Depends(require_admin_profile),
    db: Session = Depends(get_db),
) -> None:
    if admin.account_id == account_id:
        raise HTTPException(status_code=400, detail="Cannot delete your own account")
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    profiles = db.execute(select(Profile).where(Profile.account_id == account_id)).scalars().all()
    for p in profiles:
        db.delete(p)
    db.delete(account)
    db.commit()


# ── Usage ─────────────────────────────────────────────────────────────────────


class UsageRow(BaseModel):
    id: UUID
    profile_id: UUID
    agent: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_cents: int
    latency_ms: int
    ok: bool
    created_at: datetime


@router.get("/usage/summary")
def usage_summary(
    days: int = 30,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.execute(select(LLMUsage).where(LLMUsage.created_at >= since)).scalars().all()

    totals = {
        "calls": len(rows),
        "input_tokens": sum(r.input_tokens for r in rows),
        "output_tokens": sum(r.output_tokens for r in rows),
        "cost_cents": sum(r.cost_cents for r in rows),
    }

    by_agent: dict[str, dict] = {}
    for r in rows:
        a = r.agent
        if a not in by_agent:
            by_agent[a] = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_cents": 0}
        by_agent[a]["calls"] += 1
        by_agent[a]["input_tokens"] += r.input_tokens
        by_agent[a]["output_tokens"] += r.output_tokens
        by_agent[a]["cost_cents"] += r.cost_cents

    by_day: dict[str, dict] = {}
    for r in rows:
        day = r.created_at.strftime("%Y-%m-%d")
        if day not in by_day:
            by_day[day] = {"calls": 0, "cost_cents": 0}
        by_day[day]["calls"] += 1
        by_day[day]["cost_cents"] += r.cost_cents

    return {"period_days": days, "totals": totals, "by_agent": by_agent, "by_day": by_day}


@router.get("/usage", response_model=list[UsageRow])
def list_usage(
    profile_id: UUID | None = None,
    agent: str | None = None,
    since: datetime | None = None,
    limit: int = 100,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[UsageRow]:
    stmt = select(LLMUsage).order_by(LLMUsage.created_at.desc()).limit(min(limit, 1000))
    if profile_id:
        stmt = stmt.where(LLMUsage.profile_id == profile_id)
    if agent:
        stmt = stmt.where(LLMUsage.agent == agent)
    if since:
        stmt = stmt.where(LLMUsage.created_at >= since)
    rows = db.execute(stmt).scalars().all()
    return [
        UsageRow(
            id=r.id, profile_id=r.profile_id, agent=r.agent, model=r.model,
            input_tokens=r.input_tokens, output_tokens=r.output_tokens,
            cost_cents=r.cost_cents, latency_ms=r.latency_ms, ok=r.ok,
            created_at=r.created_at,
        )
        for r in rows
    ]


# ── Profile metrics ───────────────────────────────────────────────────────────


@router.get("/profiles/{profile_id}/metrics")
def profile_metrics(
    profile_id: UUID,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    p = db.get(Profile, profile_id)
    if not p:
        raise HTTPException(status_code=404, detail="Profile not found")

    since = datetime.now(timezone.utc) - timedelta(days=30)

    # LLM all-time
    usage_rows = db.execute(
        select(LLMUsage).where(LLMUsage.profile_id == profile_id)
    ).scalars().all()
    total_calls = len(usage_rows)
    total_input = sum(r.input_tokens for r in usage_rows)
    total_output = sum(r.output_tokens for r in usage_rows)
    total_cost = sum(r.cost_cents for r in usage_rows)
    ok_count = sum(1 for r in usage_rows if r.ok)
    success_rate = round(ok_count / total_calls, 3) if total_calls else 0.0
    last_call_at = max((r.created_at for r in usage_rows), default=None)

    # LLM 30d
    usage_30d = [r for r in usage_rows if r.created_at >= since]
    calls_30d = len(usage_30d)
    cost_30d = sum(r.cost_cents for r in usage_30d)

    # By-agent
    agent_map: dict[str, dict] = {}
    for r in usage_rows:
        if r.agent not in agent_map:
            agent_map[r.agent] = {"agent": r.agent, "calls": 0, "cost_cents": 0}
        agent_map[r.agent]["calls"] += 1
        agent_map[r.agent]["cost_cents"] += r.cost_cents
    by_agent = sorted(agent_map.values(), key=lambda x: x["calls"], reverse=True)

    # Jobs funnel
    job_rows = db.execute(
        select(Job).where(Job.profile_id == profile_id)
    ).scalars().all()
    jobs_applied = sum(1 for j in job_rows if j.applied_at is not None)
    jobs_rejected = sum(1 for j in job_rows if j.rejected_at is not None)
    last_job_at = max((j.updated_at for j in job_rows), default=None)

    # Documents
    def _updated(model: type, unique: bool = True) -> datetime | None:
        row = db.execute(
            select(model).where(model.profile_id == profile_id)  # type: ignore[attr-defined]
        ).scalars().first()
        return row.updated_at if row else None

    cv_rows = db.execute(
        select(MasterCV).where(MasterCV.profile_id == profile_id)
    ).scalars().all()

    # Personality
    personality_rows = db.execute(
        select(PersonalityResult).where(PersonalityResult.profile_id == profile_id)
    ).scalars().all()

    def _iso(dt: datetime | None) -> str | None:
        return dt.isoformat() if dt else None

    cv_last = max((r.updated_at for r in cv_rows), default=None)

    return {
        "llm": {
            "total_calls": total_calls,
            "total_input_tokens": total_input,
            "total_output_tokens": total_output,
            "total_cost_cents": total_cost,
            "success_rate": success_rate,
            "calls_30d": calls_30d,
            "cost_cents_30d": cost_30d,
            "by_agent": by_agent,
            "last_call_at": _iso(last_call_at),
        },
        "jobs": {
            "total": len(job_rows),
            "applied": jobs_applied,
            "rejected": jobs_rejected,
            "last_event_at": _iso(last_job_at),
        },
        "documents": {
            "career_base_updated_at": _iso(_updated(CareerBaseDoc)),
            "achievements_updated_at": _iso(_updated(AchievementDoc)),
            "positioning_updated_at": _iso(_updated(PositioningDoc)),
            "linkedin_updated_at": _iso(_updated(LinkedInDoc)),
            "master_cv_count": len(cv_rows),
            "master_cv_last_updated_at": _iso(cv_last),
        },
        "personality": [
            {"kind": r.test_kind, "taken_at": _iso(r.taken_at)}
            for r in personality_rows
        ],
    }


# ── Platform settings ─────────────────────────────────────────────────────────


class PlatformConfigOut(BaseModel):
    global_daily_budget_cents: int
    profile_daily_budget_cents: int
    coach_max_chars_per_message: int
    coach_max_turns_per_session: int
    updated_at: datetime


class PlatformConfigUpdate(BaseModel):
    global_daily_budget_cents: int = Field(ge=0)
    profile_daily_budget_cents: int = Field(ge=0)
    coach_max_chars_per_message: int = Field(ge=200, le=20000)
    coach_max_turns_per_session: int = Field(ge=5, le=500)


def _config_out(row: PlatformConfig) -> PlatformConfigOut:
    return PlatformConfigOut(
        global_daily_budget_cents=row.global_daily_budget_cents,
        profile_daily_budget_cents=row.profile_daily_budget_cents,
        coach_max_chars_per_message=row.coach_max_chars_per_message,
        coach_max_turns_per_session=row.coach_max_turns_per_session,
        updated_at=row.updated_at,
    )


@router.get("/settings", response_model=PlatformConfigOut)
def get_settings(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> PlatformConfigOut:
    row = db.get(PlatformConfig, 1)
    if not row:
        row = PlatformConfig(id=1, global_daily_budget_cents=0, profile_daily_budget_cents=0)
        db.add(row)
        db.commit()
        db.refresh(row)
    return _config_out(row)


@router.put("/settings", response_model=PlatformConfigOut)
def update_settings(
    body: PlatformConfigUpdate,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PlatformConfigOut:
    from app.services import budget as _budget
    row = db.get(PlatformConfig, 1)
    if not row:
        row = PlatformConfig(id=1)
        db.add(row)
    row.global_daily_budget_cents = body.global_daily_budget_cents
    row.profile_daily_budget_cents = body.profile_daily_budget_cents
    row.coach_max_chars_per_message = body.coach_max_chars_per_message
    row.coach_max_turns_per_session = body.coach_max_turns_per_session
    db.commit()
    db.refresh(row)
    _budget.bust_cache()
    return _config_out(row)


# ── Health ────────────────────────────────────────────────────────────────────


@router.get("/health")
def admin_health(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    api_key_set = bool(os.environ.get("ANTHROPIC_API_KEY"))
    model = os.environ.get("LLM_MODEL", "claude-opus-4-7")
    last_ok = db.execute(
        select(LLMUsage.created_at)
        .where(LLMUsage.ok == True)  # noqa: E712
        .order_by(LLMUsage.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    prompt_count = db.execute(select(func.count()).select_from(PromptTemplate)).scalar()
    return {
        "api_key_configured": api_key_set,
        "default_model": model,
        "prompt_kinds_loaded": prompt_count,
        "last_successful_call": last_ok.isoformat() if last_ok else None,
    }


# ── Product analytics ────────────────────────────────────────────────────────


class FunnelRow(BaseModel):
    cohort_week: str  # ISO date of Monday of the week (date_trunc('week', signup_at))
    cohort_size: int
    profile_created: int
    job_created: int
    job_assessed: int
    coach_message_sent: int
    return_visit: int


class TopEvent(BaseModel):
    event: str
    count: int


class RecentEvent(BaseModel):
    id: str
    created_at: str
    event: str
    account_id: str | None
    profile_id: str | None
    properties: dict


class AnalyticsResponse(BaseModel):
    funnel: list[FunnelRow]
    top_events: list[TopEvent]
    recent_events: list[RecentEvent]


# Funnel CTE: signups in the last 30 days bucketed by Monday-of-week, then
# left-joined to each account's first occurrence of each downstream milestone.
# Postgres-specific (date_trunc, INTERVAL); fine — we're targeting Postgres 16.
_FUNNEL_SQL = """
WITH signups AS (
  SELECT account_id, MIN(created_at) AS signup_at
  FROM events
  WHERE event = 'signup_completed' AND account_id IS NOT NULL
  GROUP BY account_id
),
cohorts AS (
  SELECT account_id, date_trunc('week', signup_at) AS cohort_week
  FROM signups
  WHERE signup_at >= NOW() - INTERVAL '30 days'
),
milestones AS (
  SELECT account_id, event, MIN(created_at) AS first_at
  FROM events
  WHERE account_id IS NOT NULL
    AND event IN ('profile_created','job_created','job_assessed','coach_message_sent','login_completed')
  GROUP BY account_id, event
)
SELECT
  c.cohort_week::date AS cohort_week,
  COUNT(DISTINCT c.account_id) AS cohort_size,
  COUNT(DISTINCT CASE WHEN m.event = 'profile_created'      THEN m.account_id END) AS profile_created,
  COUNT(DISTINCT CASE WHEN m.event = 'job_created'          THEN m.account_id END) AS job_created,
  COUNT(DISTINCT CASE WHEN m.event = 'job_assessed'         THEN m.account_id END) AS job_assessed,
  COUNT(DISTINCT CASE WHEN m.event = 'coach_message_sent'   THEN m.account_id END) AS coach_message_sent,
  COUNT(DISTINCT CASE WHEN m.event = 'login_completed'      THEN m.account_id END) AS return_visit
FROM cohorts c
LEFT JOIN milestones m
  ON c.account_id = m.account_id
  -- Scope to post-signup occurrences only. Without this filter a pre-signup
  -- event (legacy data, manual backfill, clock skew, re-registration) would
  -- silently count as a conversion and conversion % could exceed 100.
  AND m.first_at >= (SELECT signup_at FROM signups WHERE account_id = c.account_id)
GROUP BY c.cohort_week
ORDER BY c.cohort_week DESC
"""


@router.get("/analytics", response_model=AnalyticsResponse)
def analytics(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> AnalyticsResponse:
    """Product-analytics summary: weekly-cohort funnel, top events, recent feed.

    All three queries hit the `events` table only (no joins beyond the funnel
    CTE's self-join). Read-only — no writes.
    """
    funnel_rows = db.execute(text(_FUNNEL_SQL)).all()
    funnel = [
        FunnelRow(
            cohort_week=r.cohort_week.isoformat(),
            cohort_size=r.cohort_size,
            profile_created=r.profile_created,
            job_created=r.job_created,
            job_assessed=r.job_assessed,
            coach_message_sent=r.coach_message_sent,
            return_visit=r.return_visit,
        )
        for r in funnel_rows
    ]

    since = datetime.now(timezone.utc) - timedelta(days=30)
    top_rows = db.execute(
        select(Event.event, func.count().label("c"))
        .where(Event.created_at >= since)
        .group_by(Event.event)
        .order_by(func.count().desc())
    ).all()
    top_events = [TopEvent(event=r.event, count=r.c) for r in top_rows]

    recent_rows = db.execute(
        select(Event).order_by(Event.created_at.desc()).limit(100)
    ).scalars().all()
    recent_events = [
        RecentEvent(
            id=str(e.id),
            created_at=e.created_at.isoformat(),
            event=e.event,
            account_id=str(e.account_id) if e.account_id else None,
            profile_id=str(e.profile_id) if e.profile_id else None,
            properties=e.properties or {},
        )
        for e in recent_rows
    ]

    return AnalyticsResponse(
        funnel=funnel, top_events=top_events, recent_events=recent_events
    )
