import logging
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Date, case, cast, func, select, text
from sqlalchemy.orm import Session

from app.api.auth import _emit_auth_event
from app.api.deps import (
    _ADMIN_STEPUP_WINDOW,
    current_session,
    require_admin,
    require_admin_account,
    require_recent_admin,
)
from app.config import settings
from app.db import get_db
from app.models.access_request import AccessRequest
from app.models.account import Account
from app.models.api_write_flag import APIWriteFlag
from app.models.assessment_queue import AssessmentQueue
from app.models.auth_session import AuthSession
from app.models.coach_session import CoachSession
from app.models.event import Event
from app.models.feedback import Feedback
from app.models.invite_code import InviteCode
from app.models.job import Job
from app.models.moderation_label import ModerationLabel
from app.models.platform import PlatformConfig
from app.models.refusal import AgentRefusal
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
from app.models.usage import LLMUsage, sum_spent_cents
from app.services import billing, injection_filter, practice
from app.services.funnel import aggregate as funnel_aggregate
from app.services.funnel import weekly_cohorts
from app.services.storage import get_storage

log = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


# ── Prompts ──────────────────────────────────────────────────────────────────


# Per-prompt model routing — allowed values for the PUT body. NULL on
# either column means "use the system default" (LLM_MODEL env for model,
# no output_config.effort for thinking_effort). The frontend renders
# these as Select options with "System default" mapping to NULL on save.
#
# Single source of truth for the Admin -> Prompts Model selector: the frontend
# reads this through GET /admin/prompts/models instead of keeping its own list.
# `claude-sonnet-4-6` must stay here while migrations pin rows to it (0179 /
# 0188: fifteen kinds, achievements_extract among them). It was missing, so
# those rows rendered an empty selector and every save of them failed the
# whitelist below with a 422.
PROMPT_MODEL_LABELS: dict[str, str] = {
    "claude-sonnet-5-5": "Sonnet 5.5",
    "claude-haiku-5-5": "Haiku 5.5",
    "claude-opus-4-8": "Opus 4.8",
    "claude-sonnet-5": "Sonnet 5",
    "claude-sonnet-4-6": "Sonnet 4.6",
    "claude-haiku-4-5-20251001": "Haiku 4.5",
}
ALLOWED_PROMPT_MODELS: set[str] = set(PROMPT_MODEL_LABELS)
ALLOWED_THINKING_EFFORTS: set[str] = {"low", "medium", "high"}


class PromptOut(BaseModel):
    kind: str
    content: str
    version: int
    updated_at: datetime
    model: str | None = None
    thinking_effort: str | None = None


class PromptUpdate(BaseModel):
    content: str
    # Always-overwrite contract: every PUT writes content, model, and
    # thinking_effort to the row. The frontend (AdminPrompts.tsx) always
    # sends all three from its draft state, so partial updates never
    # happen via the UI. A client that omits `model` or `thinking_effort`
    # WILL clear the override back to NULL (system default) — this is
    # documented, not accidental. If finer-grained PATCH-like semantics
    # are ever needed, switch to `body.model_fields_set` here and require
    # callers to PATCH instead of PUT.
    model: str | None = None
    thinking_effort: str | None = None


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


def _prompt_to_out(r: PromptTemplate) -> PromptOut:
    return PromptOut(
        kind=r.kind,
        content=r.content,
        version=r.version,
        updated_at=r.updated_at,
        model=r.model,
        thinking_effort=r.thinking_effort,
    )


@router.get("/prompts", response_model=list[PromptOut])
def list_prompts(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> list[PromptOut]:
    rows = db.execute(select(PromptTemplate).order_by(PromptTemplate.kind)).scalars().all()
    return [_prompt_to_out(r) for r in rows]


@router.put("/prompts/{kind}", response_model=PromptOut)
def upsert_prompt(
    kind: str,
    body: PromptUpdate,
    # Step-up (P1-1): editing the prompt every tenant's LLM calls execute
    # must not ride a stale 30-day cookie.
    admin: Account = Depends(require_recent_admin),
    db: Session = Depends(get_db),
) -> PromptOut:
    from app.agents import _PROMPT_CACHE
    # Whitelist model + effort before any mutation. Anything outside the
    # allowed set (or anything other than NULL/sentinel "default") is
    # rejected so the DB never holds a value the agent layer can't
    # actually send to Anthropic.
    if body.model is not None:
        _validate_prompt_model(body.model)
    if body.thinking_effort is not None and body.thinking_effort not in ALLOWED_THINKING_EFFORTS:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown thinking_effort {body.thinking_effort!r}; "
            f"allowed: {sorted(ALLOWED_THINKING_EFFORTS)} or null",
        )

    row = db.execute(select(PromptTemplate).where(PromptTemplate.kind == kind)).scalar_one_or_none()
    if row:
        if row.content != body.content:
            _archive_current(db, row, admin.id)
            row.content = body.content
            row.version += 1
        # model + effort changes don't archive a new content-version row
        # (the audit trail in prompt_template_versions is content-only by
        # design). They're applied directly.
        row.model = body.model
        row.thinking_effort = body.thinking_effort
    else:
        row = PromptTemplate(
            kind=kind,
            content=body.content,
            version=1,
            model=body.model,
            thinking_effort=body.thinking_effort,
        )
        db.add(row)
    db.commit()
    db.refresh(row)
    _PROMPT_CACHE.pop(kind, None)
    return _prompt_to_out(row)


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
    # Step-up (P1-1): revert mutates the live prompt, same risk class as PUT.
    admin: Account = Depends(require_recent_admin),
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
        # Route through _prompt_to_out so model + thinking_effort survive
        # the no-op early exit (bare PromptOut constructor would drop them
        # and the frontend's `updated.model ?? DEFAULT_SENTINEL` would
        # silently snap a Sonnet-routed prompt back to "System default").
        return _prompt_to_out(row)
    _archive_current(db, row, admin.id)
    row.content = target.content
    row.version += 1
    db.commit()
    db.refresh(row)
    _PROMPT_CACHE.pop(kind, None)
    return _prompt_to_out(row)


class PromptUsageOut(BaseModel):
    agent: str
    route: str
    backend: str
    trigger: str
    frontend: str
    description: str
    user_facing: bool
    calls_30d: int
    avg_latency_ms: int
    # True when this kind's agent backs more than one prompt (the coach
    # family): stats are the shared agent total, not per-kind.
    shared: bool


class PromptModelOption(BaseModel):
    value: str
    label: str
    # What the active provider actually sends for this logical name, e.g.
    # OpenRouter sends `claude-sonnet-5-5` as `anthropic/claude-sonnet-5.5`,
    # and a Bedrock rollback sends it as Sonnet 4.6.
    runs: str


class PromptModelsOut(BaseModel):
    provider: str
    # Used when a row's `model` is NULL (LLM_MODEL env, else claude-sonnet-5-5).
    default: PromptModelOption
    options: list[PromptModelOption]
    # True on LLM_PROVIDER=openrouter: any `vendor/model` slug from the EU
    # catalogue may also be set (the editor offers a free-text field).
    accepts_openrouter_slugs: bool = False


def _validate_prompt_model(name: str) -> None:
    """422 unless ``name`` is a Claude logical name, or — on OpenRouter only —
    a slug in the EU catalogue. A slug set while on Bedrock would silently run
    on the default model (resolve_model's rollback fallback), so it is refused
    up front instead; a slug missing from the catalogue would fail every call
    of the prompt."""
    from app.agents import is_openrouter_slug

    if name in ALLOWED_PROMPT_MODELS:
        return
    if not is_openrouter_slug(name):
        raise HTTPException(
            status_code=422,
            detail=f"Unknown model {name!r}; allowed: {sorted(ALLOWED_PROMPT_MODELS)}, "
            "an OpenRouter vendor/model slug (LLM_PROVIDER=openrouter only), or null",
        )
    if settings.llm_provider != "openrouter":
        raise HTTPException(
            status_code=422,
            detail=f"{name!r} is an OpenRouter model; it can only be set while "
            f"LLM_PROVIDER=openrouter (now {settings.llm_provider!r})",
        )
    import httpx

    from app.services.model_lab import eu_catalogue_ids

    try:
        catalogue = eu_catalogue_ids()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("OpenRouter EU catalogue unavailable for prompt model check", exc_info=True)
        raise HTTPException(
            status_code=503, detail="Could not check the model against OpenRouter; try again"
        ) from e
    if name not in catalogue:
        raise HTTPException(
            status_code=422,
            detail=f"{name!r} is not in OpenRouter's EU catalogue",
        )


def _runs_as(name: str) -> str:
    """Provider id for a logical name, shortened for display: Bedrock's
    `eu.anthropic.claude-opus-4-6-v1` reads as `claude-opus-4-6`."""
    from app.agents import resolve_model

    rid = resolve_model(name)
    for prefix in ("eu.anthropic.", "anthropic.", "anthropic/"):
        rid = rid.removeprefix(prefix)
    return rid.split(":")[0].removesuffix("-v1")


def _model_option(name: str) -> PromptModelOption:
    return PromptModelOption(
        value=name, label=PROMPT_MODEL_LABELS.get(name, name), runs=_runs_as(name)
    )


@router.get("/prompts/models", response_model=PromptModelsOut)
def prompt_models(_: UUID = Depends(require_admin)) -> PromptModelsOut:
    """Model selector data for Admin -> Prompts: the allowed names, the system
    default used when a row's model is NULL, and what each one actually runs
    on the active provider."""
    from app.agents import _default_model

    return PromptModelsOut(
        provider=settings.llm_provider,
        default=_model_option(_default_model()),
        options=[_model_option(m) for m in PROMPT_MODEL_LABELS],
        accepts_openrouter_slugs=settings.llm_provider == "openrouter",
    )


@router.get("/prompts/usage", response_model=dict[str, PromptUsageOut])
def prompt_usage(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> dict[str, PromptUsageOut]:
    """The "where this prompt is used" panel data: hand-authored registry meta
    (route/backend/trigger/frontend) joined to live 30d call stats from
    llm_usage. Stats key on `agent`, which is 1:1 with kind except the coach
    family (all log under agent='coach' → shared=True)."""
    from app.services.prompt_usage import PROMPT_USAGE

    since = datetime.now(UTC) - timedelta(days=30)
    rows = db.execute(
        select(
            LLMUsage.agent,
            func.count(),
            func.coalesce(func.avg(LLMUsage.latency_ms), 0),
        )
        .where(LLMUsage.created_at >= since)
        .group_by(LLMUsage.agent)
    ).all()
    stats = {agent: (int(calls), int(avg)) for agent, calls, avg in rows}

    kinds_per_agent: dict[str, int] = {}
    for meta in PROMPT_USAGE.values():
        kinds_per_agent[meta.agent] = kinds_per_agent.get(meta.agent, 0) + 1

    out: dict[str, PromptUsageOut] = {}
    for kind, meta in PROMPT_USAGE.items():
        calls, avg = stats.get(meta.agent, (0, 0))
        out[kind] = PromptUsageOut(
            agent=meta.agent,
            route=meta.route,
            backend=meta.backend,
            trigger=meta.trigger,
            frontend=meta.frontend,
            description=meta.description,
            user_facing=meta.user_facing,
            calls_30d=calls,
            avg_latency_ms=avg,
            shared=kinds_per_agent[meta.agent] > 1,
        )
    return out


class PromptDriftOut(BaseModel):
    kind: str
    # matches: live body equals the newest audit migration's body.
    # differs: it doesn't (most often an edit made here) — the next audit
    #          migration for this kind will refuse to run and block deploy.
    # no_baseline: no audit migration owns this kind (seed-era prompt).
    # unknown: the newest migration's body is computed, not a literal.
    status: str
    baseline_migration: str | None
    live_version: int
    # The current body was written from /admin/prompts (save or revert),
    # judged from who archived the previous version. Covers kinds with
    # no baseline too.
    admin_edited: bool


@router.get("/prompts/drift", response_model=list[PromptDriftOut])
def prompt_drift(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> list[PromptDriftOut]:
    """Live prompts vs their migration baseline. Read-only. Run before
    merging a prompt PR: a `differs` kind makes that migration raise."""
    from app.services.prompt_baseline import baselines

    base = baselines()
    rows = db.execute(select(PromptTemplate).order_by(PromptTemplate.kind)).scalars().all()
    # Admin save/revert archives the outgoing version with the admin's id;
    # migrations archive with NULL. So the archive row for version N-1
    # tells us who wrote the live version N.
    archived_by = {
        (kind, version): who
        for kind, version, who in db.execute(
            select(
                PromptTemplateVersion.kind,
                PromptTemplateVersion.version,
                PromptTemplateVersion.created_by_account_id,
            )
        ).all()
    }
    out: list[PromptDriftOut] = []
    for r in rows:
        b = base.get(r.kind)
        if b is None:
            status = "no_baseline"
        elif b.body is None:
            status = "unknown"
        else:
            status = "matches" if r.content == b.body else "differs"
        out.append(
            PromptDriftOut(
                kind=r.kind,
                status=status,
                baseline_migration=b.migration if b else None,
                live_version=r.version,
                admin_edited=archived_by.get((r.kind, r.version - 1)) is not None,
            )
        )
    return out


# ── Accounts (admin view) ────────────────────────────────────────────────────


class AdminAccountOut(BaseModel):
    id: UUID
    email: str
    name: str
    is_admin: bool
    is_practitioner: bool = False
    subscription_status: str
    plan_tier: str
    billing_exempt: bool = False
    created_at: datetime
    llm_calls_30d: int = 0
    llm_cost_cents_30d: int = 0
    jobs_total: int = 0
    last_active_at: datetime | None = None


class AccountDeletePreview(BaseModel):
    account_id: UUID
    email: str
    jobs: int
    coach_sessions: int
    feedback: int
    llm_calls: int


class AdminAccountUpdate(BaseModel):
    """Admin-editable account fields.

    ``subscription_status`` and ``plan_tier`` are orthogonal — standing vs
    entitlement. See ``deps.require_good_standing`` for the full distinction.
    """

    is_admin: bool | None = None
    #: Standing. Suspension lever (abuse / fraud / chargeback), not a paywall.
    subscription_status: str | None = Field(default=None, pattern="^(active|inactive)$")
    #: Entitlement. Until a payment provider is wired this is the ONLY way to
    #: mark someone as paid — which makes manual/invoice revenue possible with
    #: no Stripe integration. Pattern mirrors the DB CHECK from migration 0092;
    #: a value outside it would be rejected by Postgres anyway, so validating
    #: here turns a 500 into a 422.
    plan_tier: str | None = Field(
        default=None, pattern="^(free|pro_monthly|pro_quarterly|pro_annual)$"
    )
    #: Comp access — full entitlements, never billed. Deliberately NOT a
    #: plan_tier value: plan_tier becomes Stripe-owned, and a comp account has
    #: no subscription to reconcile against, so a 'comp' tier would be silently
    #: reset to 'free'. Admin-only; Stripe must never write this. Migration 0196.
    billing_exempt: bool | None = None
    #: Marks the account as a human career coach (migration 0203): unlocks
    #: /practice — inviting clients and seeing what they choose to share.
    is_practitioner: bool | None = None


@router.get("/accounts", response_model=list[AdminAccountOut])
def list_accounts(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> list[AdminAccountOut]:
    # Demo accounts are managed on /admin/demo and kept out of every count here.
    accounts = db.execute(
        select(Account).where(Account.is_demo.is_(False)).order_by(Account.created_at)
    ).scalars().all()

    since = datetime.now(UTC) - timedelta(days=30)
    usage_30d: dict[UUID, tuple[int, int]] = {
        aid: (calls, cost)
        for aid, calls, cost in db.execute(
            select(
                LLMUsage.account_id,
                func.count().label("calls"),
                func.coalesce(sum_spent_cents(), 0).label("cost"),
            )
            .where(LLMUsage.created_at >= since)
            .group_by(LLMUsage.account_id)
        ).all()
    }
    jobs_totals: dict[UUID, int] = dict(
        db.execute(select(Job.account_id, func.count()).group_by(Job.account_id)).all()
    )
    last_active: dict[UUID, datetime] = dict(
        db.execute(
            select(LLMUsage.account_id, func.max(LLMUsage.created_at))
            .group_by(LLMUsage.account_id)
        ).all()
    )

    return [
        AdminAccountOut(
            id=a.id, email=a.email, name=a.name or "",
            is_admin=a.is_admin, is_practitioner=a.is_practitioner,
            subscription_status=a.subscription_status,
            plan_tier=a.plan_tier,
            billing_exempt=a.billing_exempt,
            created_at=a.created_at,
            llm_calls_30d=usage_30d.get(a.id, (0, 0))[0],
            llm_cost_cents_30d=usage_30d.get(a.id, (0, 0))[1],
            jobs_total=jobs_totals.get(a.id, 0),
            last_active_at=last_active.get(a.id),
        )
        for a in accounts
    ]


@router.patch("/accounts/{account_id}", response_model=AdminAccountOut)
def update_account(
    account_id: UUID,
    body: AdminAccountUpdate,
    request: Request,
    # Step-up (P1-1 follow-up, batch-2 postmortem): this route can set
    # is_admin=True — privilege escalation, higher impact than delete.
    admin: Account = Depends(require_recent_admin),
    db: Session = Depends(get_db),
) -> AdminAccountOut:
    admin_aid = admin.id
    a = db.get(Account, account_id)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")
    if body.is_admin is False and account_id == admin_aid:
        raise HTTPException(status_code=400, detail="Cannot remove admin from your own account")
    if body.is_admin is not None and body.is_admin != a.is_admin:
        # A4: the highest privilege on the platform — always attributable.
        _emit_auth_event(
            db,
            account_id=a.id,
            event_type="is_admin_changed",
            request=request,
            meta={"from": a.is_admin, "to": body.is_admin, "by_admin": str(admin_aid)},
        )
        a.is_admin = body.is_admin
    if body.subscription_status is not None and body.subscription_status != a.subscription_status:
        # Admin suspensions are recorded as such so a Stripe payment can't
        # lift them (0269), and audited like the other privilege changes.
        _emit_auth_event(
            db,
            account_id=a.id,
            event_type="standing_changed",
            request=request,
            meta={
                "from": a.subscription_status,
                "to": body.subscription_status,
                "by_admin": str(admin_aid),
            },
        )
        a.subscription_status = body.subscription_status
        a.suspension_reason = "admin" if body.subscription_status != "active" else None
    if body.plan_tier is not None and body.plan_tier != a.plan_tier:
        # Entitlement changes are revenue-affecting and, until Stripe lands,
        # are the only record that someone paid. Log to the append-only auth
        # trail so the change is attributable to an admin and survives the
        # account's own history.
        _emit_auth_event(
            db,
            account_id=a.id,
            event_type="plan_tier_changed",
            request=request,
            meta={"from": a.plan_tier, "to": body.plan_tier, "by_admin": str(admin_aid)},
        )
        a.plan_tier = body.plan_tier
    if body.billing_exempt is not None and body.billing_exempt != a.billing_exempt:
        # Audited for the same reason as plan_tier, and arguably more: this
        # grants paid entitlements for free and is exactly what an attacker
        # would want to set on their own account.
        _emit_auth_event(
            db,
            account_id=a.id,
            event_type="billing_exempt_changed",
            request=request,
            meta={
                "from": a.billing_exempt,
                "to": body.billing_exempt,
                "by_admin": str(admin_aid),
            },
        )
        a.billing_exempt = body.billing_exempt
    if body.is_practitioner is not None and body.is_practitioner != a.is_practitioner:
        # Audited like the other privilege flags: a coach can send
        # invitations and, once a client accepts, read what they share.
        _emit_auth_event(
            db,
            account_id=a.id,
            event_type="is_practitioner_changed",
            request=request,
            meta={
                "from": a.is_practitioner,
                "to": body.is_practitioner,
                "by_admin": str(admin_aid),
            },
        )
        a.is_practitioner = body.is_practitioner
    db.commit()
    db.refresh(a)
    return AdminAccountOut(
        id=a.id, email=a.email, name=a.name or "",
        is_admin=a.is_admin, is_practitioner=a.is_practitioner,
        subscription_status=a.subscription_status,
        plan_tier=a.plan_tier,
        billing_exempt=a.billing_exempt,
        created_at=a.created_at,
    )


@router.get("/accounts/{account_id}/delete-preview", response_model=AccountDeletePreview)
def preview_account_deletion(
    account_id: UUID,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AccountDeletePreview:
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    jobs = db.execute(
        select(func.count()).select_from(Job).where(Job.account_id == account_id)
    ).scalar() or 0
    coach = db.execute(
        select(func.count()).select_from(CoachSession).where(CoachSession.account_id == account_id)
    ).scalar() or 0
    llm_calls = db.execute(
        select(func.count()).select_from(LLMUsage).where(LLMUsage.account_id == account_id)
    ).scalar() or 0
    feedback_count = db.execute(
        select(func.count()).select_from(Feedback).where(Feedback.account_id == account_id)
    ).scalar() or 0

    return AccountDeletePreview(
        account_id=account_id,
        email=account.email,
        jobs=jobs,
        coach_sessions=coach,
        feedback=feedback_count,
        llm_calls=llm_calls,
    )


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(
    account_id: UUID,
    request: Request,
    # Step-up (P1-1): irreversible cross-tenant destruction.
    admin: Account = Depends(require_recent_admin),
    db: Session = Depends(get_db),
) -> None:
    if admin.id == account_id:
        raise HTTPException(status_code=400, detail="Cannot delete your own account")
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    # Same ordering rule as the self-serve path in accounts.py: close the Stripe
    # customer FIRST and abort if it fails. Deleting the row drops
    # `stripe_customer_id`, the only join back to Stripe, so a subscription left
    # behind would keep charging with nothing to reconcile it against — and an
    # admin deleting someone else's account is the case where that would go
    # unnoticed longest.
    try:
        outcome = billing.close_customer(account)
    except billing.BillingNotConfigured as e:
        log.error(
            "admin delete: account=%s has a stripe customer but billing is unconfigured",
            account_id,
        )
        raise HTTPException(
            status_code=503, detail="Cannot close billing right now. Please try again."
        ) from e
    except Exception as e:
        log.exception("admin delete: could not close stripe customer for account=%s", account_id)
        raise HTTPException(
            status_code=503, detail="Cannot close billing right now. Please try again."
        ) from e
    if outcome != "no-customer":
        log.info("admin delete: stripe close for account=%s -> %s", account_id, outcome)

    # Same Art. 17 gap as the self-serve path: `access_requests` has no FK to
    # accounts, so the cascade cannot reach a lead this person submitted before
    # signing up. Matched on email, the only join that exists.
    stale_leads = (
        db.execute(select(AccessRequest).where(AccessRequest.email == account.email))
        .scalars()
        .all()
    )
    for lead in stale_leads:
        db.delete(lead)
    if stale_leads:
        log.info(
            "admin delete: purged %d access_request row(s) for account=%s",
            len(stale_leads),
            account_id,
        )

    # Coach invitations still addressed only by email have no FK either
    # (accepted links cascade with the account).
    practice.purge_for_email(db, account.email)

    # GDPR Art. 17: injection-filter flags outlive the account on purpose
    # (audit trail), but the user's own text in `raw_value` must not.
    injection_filter.erase_for_account(db, account_id)

    # A4: recorded on the ADMIN's account — a row on the deleted account would
    # lose its account_id to the FK's SET NULL. The target is kept by id
    # only; its email is personal data the deletion is meant to remove.
    _emit_auth_event(
        db,
        account_id=admin.id,
        event_type="admin_deleted_account",
        request=request,
        meta={"target_account_id": str(account_id)},
    )

    db.delete(account)
    db.commit()

    # GDPR erasure parity with the self-serve path (accounts.py): rendered
    # CVs / cover letters carry PII and must not survive deletion. Keys are
    # namespaced `{account_id}/…`, so one prefix delete clears every artefact
    # (works against R2 in prod and the local filesystem in dev).
    get_storage().delete_prefix(f"{account_id}/")


# ── Usage ─────────────────────────────────────────────────────────────────────


class UsageRow(BaseModel):
    id: UUID
    account_id: UUID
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
    since = datetime.now(UTC) - timedelta(days=days)
    # P1-14: aggregate in SQL instead of loading every usage row in the
    # window into Python (same idiom as list_accounts above). COALESCE the
    # sums — SQL SUM over zero rows is NULL where the old loop returned 0.
    in_window = LLMUsage.created_at >= since

    t = db.execute(
        select(
            func.count(LLMUsage.id),
            func.coalesce(func.sum(LLMUsage.input_tokens), 0),
            func.coalesce(func.sum(LLMUsage.output_tokens), 0),
            func.coalesce(sum_spent_cents(), 0),
        ).where(in_window)
    ).one()
    totals = {
        "calls": t[0],
        "input_tokens": t[1],
        "output_tokens": t[2],
        "cost_cents": t[3],
    }

    by_agent = {
        agent: {
            "calls": calls,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_cents": cost_cents,
        }
        for agent, calls, input_tokens, output_tokens, cost_cents in db.execute(
            select(
                LLMUsage.agent,
                func.count(LLMUsage.id),
                # COALESCE on every SUM the refactor touched, not just the
                # totals (batch-4 postmortem): the columns are NOT NULL
                # today, but a future nullable column would otherwise leak
                # None where the old loop guaranteed int.
                func.coalesce(func.sum(LLMUsage.input_tokens), 0),
                func.coalesce(func.sum(LLMUsage.output_tokens), 0),
                func.coalesce(sum_spent_cents(), 0),
            )
            .where(in_window)
            .group_by(LLMUsage.agent)
        )
    }

    # CAST(created_at AS DATE) groups by calendar day in the DB session
    # timezone (UTC in every deployment) — same bucket the old Python
    # strftime produced. Formatting stays in Python.
    day_col = cast(LLMUsage.created_at, Date)
    by_day = {
        day.strftime("%Y-%m-%d"): {"calls": calls, "cost_cents": cost_cents}
        for day, calls, cost_cents in db.execute(
            select(
                day_col,
                func.count(LLMUsage.id),
                func.coalesce(sum_spent_cents(), 0),
            )
            .where(in_window)
            .group_by(day_col)
        )
    }

    return {"period_days": days, "totals": totals, "by_agent": by_agent, "by_day": by_day}


@router.get("/analytics/funnel")
def analytics_funnel(
    days: int = 30,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    # Defensive clamp so a bad query string can't blow the window math up
    # — the page renders 7 / 30 / 90, the upper bound covers a year for an
    # ad-hoc audit.
    days = max(1, min(days, 365))
    return funnel_aggregate(db, days)


@router.get("/usage", response_model=list[UsageRow])
def list_usage(
    account_id: UUID | None = None,
    agent: str | None = None,
    since: datetime | None = None,
    limit: int = 100,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[UsageRow]:
    stmt = select(LLMUsage).order_by(LLMUsage.created_at.desc()).limit(min(limit, 1000))
    if account_id:
        stmt = stmt.where(LLMUsage.account_id == account_id)
    if agent:
        stmt = stmt.where(LLMUsage.agent == agent)
    if since:
        stmt = stmt.where(LLMUsage.created_at >= since)
    rows = db.execute(stmt).scalars().all()
    return [
        UsageRow(
            id=r.id, account_id=r.account_id, agent=r.agent, model=r.model,
            input_tokens=r.input_tokens, output_tokens=r.output_tokens,
            cost_cents=r.cost_cents, latency_ms=r.latency_ms, ok=r.ok,
            created_at=r.created_at,
        )
        for r in rows
    ]


# ── Account metrics ───────────────────────────────────────────────────────────


@router.get("/accounts/{account_id}/metrics")
def account_metrics(
    account_id: UUID,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    a = db.get(Account, account_id)
    if not a:
        raise HTTPException(status_code=404, detail="Account not found")

    since = datetime.now(UTC) - timedelta(days=30)
    mine = LLMUsage.account_id == account_id

    # P1-14: every block below was a full-table load + Python loop; all of
    # it is plain aggregation. case() rather than FILTER keeps the
    # statements portable beyond Postgres.

    # LLM all-time — one aggregate row.
    (
        total_calls,
        total_input,
        total_output,
        total_cost,
        ok_count,
        last_call_at,
    ) = db.execute(
        select(
            func.count(LLMUsage.id),
            func.coalesce(func.sum(LLMUsage.input_tokens), 0),
            func.coalesce(func.sum(LLMUsage.output_tokens), 0),
            func.coalesce(sum_spent_cents(), 0),
            func.coalesce(func.sum(case((LLMUsage.ok, 1), else_=0)), 0),
            func.max(LLMUsage.created_at),
        ).where(mine)
    ).one()
    success_rate = round(ok_count / total_calls, 3) if total_calls else 0.0

    # LLM 30d
    calls_30d, cost_30d = db.execute(
        select(
            func.count(LLMUsage.id),
            func.coalesce(sum_spent_cents(), 0),
        ).where(mine, LLMUsage.created_at >= since)
    ).one()

    # By-agent, ordered by call volume in SQL (same sort the Python pass did).
    by_agent = [
        {"agent": agent, "calls": calls, "cost_cents": cost_cents}
        for agent, calls, cost_cents in db.execute(
            select(
                LLMUsage.agent,
                func.count(LLMUsage.id),
                sum_spent_cents(),
            )
            .where(mine)
            .group_by(LLMUsage.agent)
            .order_by(func.count(LLMUsage.id).desc())
        )
    ]

    # Jobs funnel — one aggregate row.
    jobs_total, jobs_applied, jobs_rejected, last_job_at = db.execute(
        select(
            func.count(Job.id),
            func.coalesce(func.sum(case((Job.applied_at.isnot(None), 1), else_=0)), 0),
            func.coalesce(func.sum(case((Job.rejected_at.isnot(None), 1), else_=0)), 0),
            func.max(Job.updated_at),
        ).where(Job.account_id == account_id)
    ).one()

    # Documents — narrow scalar instead of loading whole doc rows (these
    # carry large content_md payloads the endpoint never reads).
    # account_id is UNIQUE on all four doc models, so .first() is
    # effectively .one_or_none() — the old full-row load relied on the
    # same invariant.
    def _updated(model: type) -> datetime | None:
        return db.execute(
            select(model.updated_at).where(  # type: ignore[attr-defined]
                model.account_id == account_id  # type: ignore[attr-defined]
            )
        ).scalars().first()

    cv_count, cv_last = db.execute(
        select(func.count(MasterCV.id), func.max(MasterCV.updated_at)).where(
            MasterCV.account_id == account_id
        )
    ).one()

    # Personality — only the two serialized columns.
    personality_rows = db.execute(
        select(PersonalityResult.test_kind, PersonalityResult.taken_at).where(
            PersonalityResult.account_id == account_id
        )
    ).all()

    def _iso(dt: datetime | None) -> str | None:
        return dt.isoformat() if dt else None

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
            "total": jobs_total,
            "applied": jobs_applied,
            "rejected": jobs_rejected,
            "last_event_at": _iso(last_job_at),
        },
        "documents": {
            "career_base_updated_at": _iso(_updated(CareerBaseDoc)),
            "achievements_updated_at": _iso(_updated(AchievementDoc)),
            "positioning_updated_at": _iso(_updated(PositioningDoc)),
            "linkedin_updated_at": _iso(_updated(LinkedInDoc)),
            "master_cv_count": cv_count,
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
    account_daily_budget_cents: int
    coach_max_chars_per_message: int
    coach_max_turns_per_session: int
    #: Playback mode for the career coach (migration 0273).
    coach_auto_synthesis: bool
    #: Effective free-tier allowances (code defaults + overrides), and the code
    #: defaults so the page can show what "reset" means. Migration 0209.
    free_limits: dict[str, int]
    free_limit_defaults: dict[str, int]
    updated_at: datetime


class PlatformConfigUpdate(BaseModel):
    global_daily_budget_cents: int = Field(ge=0)
    account_daily_budget_cents: int = Field(ge=0)
    coach_max_chars_per_message: int = Field(ge=200, le=20000)
    coach_max_turns_per_session: int = Field(ge=5, le=500)
    # Omitted = unchanged (older clients don't send it).
    coach_auto_synthesis: bool | None = None
    # Omitted = unchanged. Keys outside the quota kinds are rejected.
    free_limits: dict[str, int] | None = None

    @field_validator("free_limits")
    @classmethod
    def _known_kinds(cls, v: dict[str, int] | None) -> dict[str, int] | None:
        if v is None:
            return v
        from app.services.quotas import _FREE_LIMITS

        unknown = set(v) - set(_FREE_LIMITS)
        if unknown:
            raise ValueError(f"unknown quota kinds: {sorted(unknown)}")
        if any(n < 0 or n > 100_000 for n in v.values()):
            raise ValueError("limits must be between 0 and 100000")
        return v


def _config_out(row: PlatformConfig, db: Session) -> PlatformConfigOut:
    from app.services.quotas import _FREE_LIMITS, free_limits

    return PlatformConfigOut(
        free_limits=dict(free_limits(db)),
        free_limit_defaults=dict(_FREE_LIMITS),
        global_daily_budget_cents=row.global_daily_budget_cents,
        account_daily_budget_cents=row.account_daily_budget_cents,
        coach_max_chars_per_message=row.coach_max_chars_per_message,
        coach_max_turns_per_session=row.coach_max_turns_per_session,
        coach_auto_synthesis=bool(row.coach_auto_synthesis),
        updated_at=row.updated_at,
    )


@router.get("/settings", response_model=PlatformConfigOut)
def get_settings(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> PlatformConfigOut:
    row = db.get(PlatformConfig, 1)
    if not row:
        row = PlatformConfig(id=1, global_daily_budget_cents=0, account_daily_budget_cents=0)
        db.add(row)
        db.commit()
        db.refresh(row)
    return _config_out(row, db)


@router.put("/settings", response_model=PlatformConfigOut)
def update_settings(
    body: PlatformConfigUpdate,
    # Step-up (P1-1 follow-up, batch-2 postmortem): budget caps + coach
    # limits are platform-wide levers — a zeroed budget silently kills
    # every tenant's LLM calls.
    _: Account = Depends(require_recent_admin),
    db: Session = Depends(get_db),
) -> PlatformConfigOut:
    from app.services import budget as _budget
    row = db.get(PlatformConfig, 1)
    if not row:
        row = PlatformConfig(id=1)
        db.add(row)
    row.global_daily_budget_cents = body.global_daily_budget_cents
    row.account_daily_budget_cents = body.account_daily_budget_cents
    row.coach_max_chars_per_message = body.coach_max_chars_per_message
    row.coach_max_turns_per_session = body.coach_max_turns_per_session
    if body.coach_auto_synthesis is not None:
        row.coach_auto_synthesis = body.coach_auto_synthesis
    if body.free_limits is not None:
        from app.services.quotas import _FREE_LIMITS

        # Store only what differs from the code default, so a later change to
        # a default still reaches every kind the admin never touched.
        row.free_limits = {
            k: n for k, n in body.free_limits.items() if n != _FREE_LIMITS[k]  # type: ignore[index]
        } or None
    db.commit()
    db.refresh(row)
    _budget.bust_cache()
    return _config_out(row, db)


# ── Invite codes (friends-and-family signup gate) ─────────────────────────────


class InviteCodeOut(BaseModel):
    id: UUID
    label: str
    max_uses: int
    uses: int
    grants_full_access: bool
    expires_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class InviteListOut(BaseModel):
    invites_required: bool
    # Migration 0209: 0 = no cap. `signed_up` is what counts against it
    # (verified, non-demo accounts) so the page can show "12 of 30".
    signup_cap: int
    signed_up: int
    codes: list[InviteCodeOut]


class InviteCreate(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    max_uses: int = Field(default=1, ge=1, le=1000)
    expires_at: datetime | None = None
    # Beta-tester code: the redeeming account is billing_exempt (full access).
    grants_full_access: bool = False


class InviteCreated(BaseModel):
    invite: InviteCodeOut
    # The raw code — shown ONCE; only its hash is stored.
    code: str
    signup_url: str


class InviteToggle(BaseModel):
    invites_required: bool
    # Omitted = leave the cap as it is, so an older client toggling the gate
    # can't reset it. 0 = no cap.
    signup_cap: int | None = Field(default=None, ge=0, le=100_000)


def _invite_out(row: InviteCode) -> InviteCodeOut:
    return InviteCodeOut(
        id=row.id,
        label=row.label,
        max_uses=row.max_uses,
        uses=row.uses,
        grants_full_access=row.grants_full_access,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
    )


def _invites_required(db: Session) -> bool:
    cfg = db.get(PlatformConfig, 1)
    return bool(cfg.invites_required) if cfg else False


def _list_invites(db: Session) -> InviteListOut:
    rows = (
        db.execute(select(InviteCode).order_by(InviteCode.created_at.desc()))
        .scalars()
        .all()
    )
    from app.services import signup_cap

    return InviteListOut(
        invites_required=_invites_required(db),
        signup_cap=signup_cap.cap(db),
        signed_up=signup_cap.signed_up(db),
        codes=[_invite_out(r) for r in rows],
    )


@router.get("/invites", response_model=InviteListOut)
def list_invites(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> InviteListOut:
    """List invite codes (metadata only — never the raw code) + the gate state."""
    return _list_invites(db)


@router.put("/invites/settings", response_model=InviteListOut)
def set_invites_required(
    body: InviteToggle,
    # Invite management is plain-admin, not step-up: the beta admin flips the
    # gate / mints codes often enough that a 1h re-auth made the page unusable.
    # Lower-stakes than account deletion / prompt edits, which keep step-up.
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> InviteListOut:
    cfg = db.get(PlatformConfig, 1)
    if cfg is None:
        cfg = PlatformConfig(id=1)
        db.add(cfg)
    cfg.invites_required = body.invites_required
    if body.signup_cap is not None:
        cfg.signup_cap = body.signup_cap
    db.commit()
    return _list_invites(db)


#: Full-access codes hand out billing_exempt, so they are single-use and
#: short-lived (owner decision Dec 5 2026, bug hunt item 12).
FULL_ACCESS_DEFAULT_TTL = timedelta(days=14)
FULL_ACCESS_MAX_TTL = timedelta(days=30)


@router.post("/invites", response_model=InviteCreated)
def create_invite(
    body: InviteCreate,
    request: Request,
    admin: Account = Depends(require_admin_account),
    session_row: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> InviteCreated:
    """Mint an invite code. Returns the raw code ONCE (+ a ready-to-share link).

    Free-tier codes stay plain-admin (minted often). A full-access code grants
    billing_exempt, the same privilege the step-up'd account update audits, so
    it needs step-up too, is single-use, expires within 30 days and is logged.
    """
    from app.config import settings
    from app.services import invites

    expires_at = body.expires_at
    if body.grants_full_access:
        now = datetime.now(UTC)
        if now - session_row.created_at > _ADMIN_STEPUP_WINDOW:
            raise HTTPException(status_code=403, detail="reauth_required")
        if body.max_uses != 1:
            raise HTTPException(
                status_code=422, detail="Full-access codes are single-use (max uses 1)."
            )
        if expires_at is None:
            expires_at = now + FULL_ACCESS_DEFAULT_TTL
        elif expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at > now + FULL_ACCESS_MAX_TTL:
            raise HTTPException(
                status_code=422, detail="Full-access codes must expire within 30 days."
            )

    row, raw = invites.mint(
        db,
        label=body.label,
        max_uses=body.max_uses,
        expires_at=expires_at,
        grants_full_access=body.grants_full_access,
        created_by=admin.id,
    )
    if body.grants_full_access:
        _emit_auth_event(
            db,
            account_id=admin.id,
            event_type="full_access_invite_minted",
            request=request,
            meta={
                "invite_id": str(row.id),
                "label": body.label,
                "expires_at": expires_at.isoformat() if expires_at else None,
            },
        )
    db.commit()
    db.refresh(row)
    signup_url = f"{settings.base_url.rstrip('/')}/signup?invite={raw}"
    return InviteCreated(invite=_invite_out(row), code=raw, signup_url=signup_url)


@router.post("/invites/{invite_id}/revoke", status_code=204)
def revoke_invite(
    invite_id: UUID,
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    from app.services import invites

    if not invites.revoke(db, invite_id):
        raise HTTPException(status_code=404, detail="Invite not found")
    db.commit()
    return Response(status_code=204)


# ── Access requests (segment-page leads) ──────────────────────────────────────


class AccessRequestOut(BaseModel):
    id: UUID
    name: str | None
    email: str
    segment: str
    message: str | None
    source_page: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("/leads", response_model=list[AccessRequestOut])
def list_access_requests(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
    segment: str | None = Query(default=None, pattern="^(coach|company|contact|waitlist)$"),
    limit: int = 200,
) -> list[AccessRequestOut]:
    """List inbound segment leads (most recent first), optionally filtered by
    segment. Mirrors the feedback/invite admin-list pattern."""
    stmt = select(AccessRequest).order_by(AccessRequest.created_at.desc())
    if segment:
        stmt = stmt.where(AccessRequest.segment == segment)
    rows = db.execute(stmt.limit(min(max(limit, 1), 500))).scalars().all()
    return [AccessRequestOut.model_validate(r) for r in rows]


# ── Health ────────────────────────────────────────────────────────────────────


@router.get("/health")
def admin_health(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> dict:
    """Operational snapshot for the admin Health page.

    Every field is a read-only aggregate over tables that already exist —
    no schema dependency beyond what production runs. The page is admin-only
    and polled by a single operator, so the handful of small aggregates here
    are not a hot path. Monetary values are returned as integer cents; the
    frontend formats them.
    """
    from app.models.auth_event import AuthEvent

    now = datetime.now(UTC)
    since_24h = now - timedelta(days=1)
    since_7d = now - timedelta(days=7)
    since_1h = now - timedelta(hours=1)

    # ── Connectivity ──────────────────────────────────────────────────────
    # ── Connectivity, post-Bedrock ────────────────────────────────────────
    # This used to be `bool(os.environ.get("ANTHROPIC_API_KEY"))`, which was
    # correct until the 2026-08-16 Bedrock cutover and false afterwards:
    # production runs LLM_PROVIDER=bedrock and authenticates with AWS creds, so
    # ANTHROPIC_API_KEY is legitimately unset. The page rendered a red
    # "NOT SET — LLM calls will fail" directly above rows showing 7/7 successful
    # calls. A permanently-red alarm on a healthy system is worse than no alarm:
    # it teaches the operator to skip the row, and the row is the first thing on
    # the page.
    #
    # `agents.llm_configured()` already encodes the provider-aware answer and
    # was sitting unused here. Reported alongside the provider so the label can
    # say which credential actually matters.
    from app.agents import _default_model, llm_configured, resolve_model

    llm_ok = llm_configured()
    llm_provider = settings.llm_provider
    # Whether spend-anomaly pages can actually be delivered. The detector
    # writes its auth_events row regardless, so an unset FOUNDER_EMAIL does not
    # look like a failure anywhere — `spend_anomalies_24h` below keeps counting
    # while nobody is told. That is the exact "detection without notification"
    # gap the paging ship closed, and it would reappear silently through
    # configuration. Surfaced next to the count it invalidates.
    # `resend_api_key` until 2026-09-26; the mail provider is SES now, and the
    # credential check has to follow the provider or this row goes
    # permanently red — the same defect described two comments down.
    spend_paging_ok = bool(settings.founder_email) and bool(
        settings.ses_access_key_id or settings.aws_access_key_id
    )
    # ── Backup: OUTCOME, not configuration ────────────────────────────────
    # This reported `settings.backup_*` until 2026-08-22, which could never work:
    # the backup credentials live on `clarumen-cron` ALONE (deliberately — a
    # backup the app's own credentials can delete is not a backup), and this
    # endpoint is served by `clarumen-api`. The row read "NOT SET" permanently no
    # matter how correct the setup was — the same permanently-red-alarm defect
    # `api_key_configured` had after the Bedrock cutover, reintroduced hours
    # after fixing it.
    #
    # Configuration is per-process; outcome is shared state. A row written by the
    # cron and read here crosses the boundary env vars cannot, and answers the
    # better question: not "is it configured" but "when did one last succeed".
    # Config also cannot detect the failure that matters most — a backup that was
    # configured correctly and then silently stopped. Config says yes right up
    # until the restore fails.
    from app.models.backup_run import BackupRun

    last_backup = db.execute(
        select(BackupRun.started_at, BackupRun.size_bytes)
        .where(BackupRun.ok.is_(True))
        .order_by(BackupRun.started_at.desc())
        .limit(1)
    ).first()
    last_backup_at = last_backup[0] if last_backup else None
    last_backup_bytes = last_backup[1] if last_backup else None
    # Hours since the last SUCCESS. The cron runs daily, so anything past ~48h
    # means at least one run was missed or failed — the frontend tones on this.
    backup_age_h = (
        int((now - last_backup_at).total_seconds() // 3600) if last_backup_at else None
    )
    # The most recent attempt, successful or not. Distinguishing "the last run
    # failed" from "nothing has run for days" matters: they need different
    # responses, and a success-only view cannot tell them apart.
    last_attempt = db.execute(
        select(BackupRun.ok, BackupRun.error)
        .order_by(BackupRun.started_at.desc())
        .limit(1)
    ).first()
    last_backup_error = (
        (last_attempt[1] or "")[:300] if last_attempt and not last_attempt[0] else None
    )
    # The logical name, and what it actually resolves to. These can differ:
    # on a Bedrock rollback `claude-sonnet-5-5` is sent as Sonnet 4.6, and the
    # page once reported Opus 4.8 while Bedrock served 4.6. Usage logging and
    # pricing keep the logical name by design (see resolve_model's docstring),
    # which is why the difference is invisible everywhere else.
    model = _default_model()
    model_resolved = resolve_model(model)
    prompt_count = db.execute(select(func.count()).select_from(PromptTemplate)).scalar()

    t0 = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        database_ok = True
    except Exception:  # pragma: no cover - if this fails the request already would
        database_ok = False
    database_ping_ms = int((time.perf_counter() - t0) * 1000)

    # ── Workers & queue ──────────────────────────────────────────────────
    # One grouped pass for the state histogram; a second tiny query for the
    # "stuck" case (running rows whose lease expired — the worker died
    # mid-job and the reaper hasn't reclaimed them yet).
    queue_counts = dict(
        db.execute(
            select(AssessmentQueue.state, func.count()).group_by(AssessmentQueue.state)
        ).all()
    )
    queue_pending = int(queue_counts.get("pending", 0))
    queue_running = int(queue_counts.get("running", 0))
    queue_stuck = (
        db.execute(
            select(func.count())
            .select_from(AssessmentQueue)
            .where(AssessmentQueue.state == "running", AssessmentQueue.lease_until < now)
        ).scalar()
        or 0
    )
    oldest_pending = db.execute(
        select(func.min(AssessmentQueue.enqueued_at)).where(
            AssessmentQueue.state == "pending"
        )
    ).scalar()
    queue_oldest_pending_age_s = (
        int((now - oldest_pending).total_seconds()) if oldest_pending else None
    )
    # Last time any worker touched the queue. Idle (no pending work) + a stale
    # timestamp is healthy; the frontend only flags "behind" when pending work
    # is aging past threshold.
    worker_last_active = db.execute(
        select(func.max(AssessmentQueue.updated_at)).where(
            AssessmentQueue.state.in_(("running", "succeeded", "failed"))
        )
    ).scalar()

    # ── LLM activity (last 24h) ──────────────────────────────────────────
    llm_row = db.execute(
        select(
            func.count().label("calls"),
            func.coalesce(
                func.sum(case((LLMUsage.ok.is_(True), 1), else_=0)), 0
            ).label("ok"),
            func.percentile_cont(0.95)
            .within_group(LLMUsage.latency_ms)
            .label("p95"),
        ).where(LLMUsage.created_at >= since_24h)
    ).one()
    llm_calls_24h = int(llm_row.calls)
    llm_ok_24h = int(llm_row.ok)
    llm_p95_latency_ms = int(llm_row.p95) if llm_row.p95 is not None else None

    last_ok = db.execute(
        select(LLMUsage.created_at)
        .where(LLMUsage.ok == True)  # noqa: E712
        .order_by(LLMUsage.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    # ── Spend ────────────────────────────────────────────────────────────
    spend_today_cents = (
        db.execute(
            select(func.coalesce(sum_spent_cents(), 0)).where(
                LLMUsage.created_at >= since_24h
            )
        ).scalar()
        or 0
    )
    spend_last_1h_cents = (
        db.execute(
            select(func.coalesce(sum_spent_cents(), 0)).where(
                LLMUsage.created_at >= since_1h
            )
        ).scalar()
        or 0
    )
    cfg = db.get(PlatformConfig, 1)
    daily_budget_cents = cfg.global_daily_budget_cents if cfg else 0
    # Both caps, not just the global one. `budget.check` enforces them
    # independently — an account can be blocked while the platform total is
    # nowhere near its ceiling — so showing only the global figure hid the limit
    # a user is far more likely to hit.
    account_budget_cents = cfg.account_daily_budget_cents if cfg else 0
    top_model = db.execute(
        select(
            LLMUsage.model,
            func.coalesce(sum_spent_cents(), 0).label("cents"),
        )
        .where(LLMUsage.created_at >= since_24h)
        .group_by(LLMUsage.model)
        .order_by(sum_spent_cents().desc())
        .limit(1)
    ).first()
    top_model_today = (
        {"model": top_model.model, "cents": int(top_model.cents)} if top_model else None
    )

    # ── Usage pulse ──────────────────────────────────────────────────────
    active_users_24h = (
        db.execute(
            select(func.count())
            .select_from(Account)
            .where(Account.last_home_at >= since_24h)
        ).scalar()
        or 0
    )
    active_users_7d = (
        db.execute(
            select(func.count())
            .select_from(Account)
            .where(Account.last_home_at >= since_7d)
        ).scalar()
        or 0
    )
    assessments_24h = (
        db.execute(
            select(func.count())
            .select_from(AssessmentQueue)
            .where(
                AssessmentQueue.state == "succeeded",
                AssessmentQueue.updated_at >= since_24h,
            )
        ).scalar()
        or 0
    )
    coach_sessions_24h = (
        db.execute(
            select(func.count())
            .select_from(CoachSession)
            .where(CoachSession.created_at >= since_24h)
        ).scalar()
        or 0
    )

    # ── Safety & moderation (last 24h) ───────────────────────────────────
    def _auth_event_count(event_type: str) -> int:
        return int(
            db.execute(
                select(func.count())
                .select_from(AuthEvent)
                .where(
                    AuthEvent.event_type == event_type,
                    AuthEvent.created_at >= since_24h,
                )
            ).scalar()
            or 0
        )

    output_flags_24h = _auth_event_count("llm_output_flagged")
    spend_anomalies_24h = _auth_event_count("spend_anomaly_flagged")
    agent_refusals_24h = (
        db.execute(
            select(func.count())
            .select_from(AgentRefusal)
            .where(AgentRefusal.created_at >= since_24h)
        ).scalar()
        or 0
    )

    # Classifier fail-open counters (process-local, since this api process
    # started). Both safety + topic classifiers fail open on error; a non-zero
    # count here means a safety layer has been silently degraded — watch this
    # during the launch window.
    from app.services import classifier_health

    classifier_fail_open = classifier_health.snapshot()

    return {
        "llm_configured": llm_ok,
        "llm_provider": llm_provider,
        "llm_region": (
            settings.aws_region if llm_provider == "bedrock"
            else "eu (openrouter)" if llm_provider == "openrouter"
            else None
        ),
        "default_model": model,
        "default_model_resolved": model_resolved,
        "prompt_kinds_loaded": prompt_count,
        "classifier_fail_open_since_start": classifier_fail_open,
        "database_ok": database_ok,
        "database_ping_ms": database_ping_ms,
        "queue_pending": queue_pending,
        "queue_running": queue_running,
        "queue_stuck": int(queue_stuck),
        "queue_oldest_pending_age_s": queue_oldest_pending_age_s,
        "worker_last_active": worker_last_active.isoformat() if worker_last_active else None,
        "llm_calls_24h": llm_calls_24h,
        "llm_ok_24h": llm_ok_24h,
        "llm_p95_latency_ms": llm_p95_latency_ms,
        "last_successful_call": last_ok.isoformat() if last_ok else None,
        "spend_today_cents": int(spend_today_cents),
        "spend_last_1h_cents": int(spend_last_1h_cents),
        "daily_budget_cents": int(daily_budget_cents),
        "account_daily_budget_cents": int(account_budget_cents),
        "top_model_today": top_model_today,
        "active_users_24h": int(active_users_24h),
        "active_users_7d": int(active_users_7d),
        "assessments_24h": int(assessments_24h),
        "coach_sessions_24h": int(coach_sessions_24h),
        "spend_anomalies_24h": spend_anomalies_24h,
        "spend_paging_configured": spend_paging_ok,
        "last_backup_at": last_backup_at.isoformat() if last_backup_at else None,
        "last_backup_age_h": backup_age_h,
        "last_backup_bytes": last_backup_bytes,
        "last_backup_error": last_backup_error,
        "output_flags_24h": output_flags_24h,
        "agent_refusals_24h": int(agent_refusals_24h),
    }


# ── Product analytics ────────────────────────────────────────────────────────


class FunnelRow(BaseModel):
    cohort_week: str  # ISO date of Monday of the week (date_trunc('week', signup_at))
    cohort_size: int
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
    properties: dict


class SurfaceView(BaseModel):
    """One row of the P4 surface-usage aggregate. `tab` is None for
    surfaces without sub-tabs. Aggregate-only by design — the privacy
    policy's Art. 6(1)(f) claim covers 'aggregated, pseudonymous' usage
    analytics; no per-user surface timeline exists anywhere."""

    surface: str
    tab: str | None
    views: int
    accounts: int


class AnalyticsResponse(BaseModel):
    funnel: list[FunnelRow]
    top_events: list[TopEvent]
    recent_events: list[RecentEvent]
    surface_usage: list[SurfaceView]


@router.get("/analytics", response_model=AnalyticsResponse)
def analytics(
    _: UUID = Depends(require_admin), db: Session = Depends(get_db)
) -> AnalyticsResponse:
    """Product-analytics summary: weekly-cohort funnel, top events, recent
    feed. The funnel SQL lives in `services/funnel.py::weekly_cohorts`
    (Batch 6 consolidation — both funnel implementations in one module)."""
    funnel_rows = weekly_cohorts(db, days=30)
    funnel = [
        FunnelRow(
            cohort_week=r.cohort_week.isoformat(),
            cohort_size=r.cohort_size,
            job_created=r.job_created,
            job_assessed=r.job_assessed,
            coach_message_sent=r.coach_message_sent,
            return_visit=r.return_visit,
        )
        for r in funnel_rows
    ]

    since = datetime.now(UTC) - timedelta(days=30)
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
            properties=e.properties or {},
        )
        for e in recent_rows
    ]

    # P4 surface-usage aggregate. The event='surface_viewed' filter rides
    # ix_events_event_created; the JSONB group-by is a seq scan over that
    # slice — acceptable at beta volume (expression index deferred, see
    # api/funnel.py).
    surface_col = Event.properties["surface"].astext
    tab_col = Event.properties["tab"].astext
    surface_rows = db.execute(
        select(
            surface_col.label("surface"),
            tab_col.label("tab"),
            func.count().label("views"),
            func.count(func.distinct(Event.account_id)).label("accounts"),
        )
        .where(Event.event == "surface_viewed", Event.created_at >= since)
        .group_by(surface_col, tab_col)
        .order_by(func.count().desc())
    ).all()
    surface_usage = [
        SurfaceView(
            surface=r.surface or "?", tab=r.tab, views=r.views, accounts=r.accounts
        )
        for r in surface_rows
    ]

    return AnalyticsResponse(
        funnel=funnel,
        top_events=top_events,
        recent_events=recent_events,
        surface_usage=surface_usage,
    )


# ── Moderation queue (Round 1 #2) ───────────────────────────────────────────


class APIWriteFlagOut(BaseModel):
    id: UUID
    account_id: UUID
    account_email: str | None
    endpoint: str
    field_name: str
    raw_value: str
    matched_pattern: str
    status: str | None
    reviewed_at: datetime | None
    reviewed_by: UUID | None
    created_at: datetime


class APIWriteFlagPatch(BaseModel):
    status: str = Field(pattern=r"^(reviewed|dismissed|escalated)$")


class AgentRefusalOut(BaseModel):
    id: UUID
    account_id: UUID
    account_email: str | None
    agent: str
    reason: str
    raw_input: str
    classifier_response: dict | None
    created_at: datetime


def _flag_with_email_to_out(flag: APIWriteFlag, email: str | None) -> APIWriteFlagOut:
    # account_id nulls on account erasure (0158); account_ref keeps the
    # identifier, so the moderation UI always shows which account flagged.
    # A None email is the "account erased" signal.
    return APIWriteFlagOut(
        id=flag.id,
        account_id=flag.account_id or flag.account_ref,
        account_email=email,
        endpoint=flag.endpoint,
        field_name=flag.field_name,
        raw_value=flag.raw_value,
        matched_pattern=flag.matched_pattern,
        status=flag.status,
        reviewed_at=flag.reviewed_at,
        reviewed_by=flag.reviewed_by,
        created_at=flag.created_at,
    )


@router.get("/moderation/api-writes", response_model=list[APIWriteFlagOut])
def list_api_write_flags(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
    status: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[APIWriteFlagOut]:
    """List API write flags. `status` filter accepts:
    'unreviewed' (NULL status), 'reviewed', 'dismissed', 'escalated',
    or None for all.
    """
    stmt = (
        select(APIWriteFlag, Account.email)
        .outerjoin(Account, Account.id == APIWriteFlag.account_id)
        .order_by(APIWriteFlag.created_at.desc())
        .limit(limit)
    )
    if status == "unreviewed":
        stmt = stmt.where(APIWriteFlag.status.is_(None))
    elif status in ("reviewed", "dismissed", "escalated"):
        stmt = stmt.where(APIWriteFlag.status == status)
    rows = db.execute(stmt).all()
    return [_flag_with_email_to_out(flag, email) for flag, email in rows]


@router.patch("/moderation/api-writes/{flag_id}", response_model=APIWriteFlagOut)
def update_api_write_flag(
    flag_id: UUID,
    body: APIWriteFlagPatch,
    admin: Account = Depends(require_admin_account),
    db: Session = Depends(get_db),
) -> APIWriteFlagOut:
    # Single joined load — same shape as the list endpoint — so we don't
    # round-trip a second SELECT for the email after commit. Outer join:
    # since 0158 `account_id` nulls on account erasure, so detached flag
    # rows must stay triageable (email comes back None).
    result = db.execute(
        select(APIWriteFlag, Account.email)
        .outerjoin(Account, Account.id == APIWriteFlag.account_id)
        .where(APIWriteFlag.id == flag_id)
    ).first()
    if result is None:
        raise HTTPException(status_code=404, detail="Flag not found")
    flag, email = result
    flag.status = body.status
    flag.reviewed_at = datetime.now(UTC)
    flag.reviewed_by = admin.id
    db.commit()
    db.refresh(flag)
    return _flag_with_email_to_out(flag, email)


class LLMOutputFlagOut(BaseModel):
    id: UUID
    account_id: UUID | None
    account_email: str | None
    pattern: str
    agent_name: str
    excerpt: str
    request_id: str | None
    created_at: datetime


@router.get("/moderation/output-flags", response_model=list[LLMOutputFlagOut])
def list_llm_output_flags(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
    pattern: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[LLMOutputFlagOut]:
    """Read-only view onto auth_events tagged ``event_type='llm_output_flagged'``
    (Bucket B B7 output post-validation). Each row is a model response that
    matched one of the suspicious patterns in ``services/output_filter.py``
    — envelope-tag echo, system-prompt echo, jailbreak echo.

    Flag-don't-block: the response already went to the user; this surface
    is for after-the-fact triage. Pairs with the API write flags + agent
    refusals viewers on the same page so an admin has one place to see
    all three sides of the moderation surface (input flags, refusals,
    output flags).
    """
    from app.models.auth_event import AuthEvent

    stmt = (
        select(AuthEvent, Account.email)
        .outerjoin(Account, Account.id == AuthEvent.account_id)
        .where(AuthEvent.event_type == "llm_output_flagged")
        .order_by(AuthEvent.created_at.desc())
        .limit(limit)
    )
    rows = db.execute(stmt).all()
    out: list[LLMOutputFlagOut] = []
    for ev, email in rows:
        meta = ev.meta or {}
        if pattern and meta.get("pattern") != pattern:
            continue
        out.append(
            LLMOutputFlagOut(
                id=ev.id,
                account_id=ev.account_id,
                account_email=email,
                pattern=str(meta.get("pattern", "unknown")),
                agent_name=str(meta.get("agent_name", "unknown")),
                excerpt=str(meta.get("excerpt", "")),
                request_id=ev.request_id,
                created_at=ev.created_at,
            )
        )
    return out


class SpendAnomalyOut(BaseModel):
    id: UUID
    account_id: UUID | None
    account_email: str | None
    trip_reason: str
    s_1h_cents: int
    s_24h_cents: int
    daily_cap_cents: int
    request_id: str | None
    created_at: datetime


@router.get("/moderation/spend-anomalies", response_model=list[SpendAnomalyOut])
def list_spend_anomalies(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[SpendAnomalyOut]:
    """Read-only view onto auth_events tagged ``event_type='spend_anomaly_flagged'``
    (Bucket B B8 per-account spend anomaly). Each row is a moment when the
    detector observed either a ratio-burst (1h spend > 3× prior-23h avg) or
    a slow burn (24h spend > 50% of daily cap) on a single account.

    These are alerts, not moderation items — no ack action. Founder
    investigation lever is to inspect the account + ``/auth/sessions``
    revoke if a compromised cookie is suspected.
    """
    from app.models.auth_event import AuthEvent

    stmt = (
        select(AuthEvent, Account.email)
        .outerjoin(Account, Account.id == AuthEvent.account_id)
        .where(AuthEvent.event_type == "spend_anomaly_flagged")
        .order_by(AuthEvent.created_at.desc())
        .limit(limit)
    )
    rows = db.execute(stmt).all()
    out: list[SpendAnomalyOut] = []
    for ev, email in rows:
        meta = ev.meta or {}
        out.append(
            SpendAnomalyOut(
                id=ev.id,
                account_id=ev.account_id,
                account_email=email,
                trip_reason=str(meta.get("trip_reason", "unknown")),
                s_1h_cents=int(meta.get("s_1h_cents", 0) or 0),
                s_24h_cents=int(meta.get("s_24h_cents", 0) or 0),
                daily_cap_cents=int(meta.get("daily_cap_cents", 0) or 0),
                request_id=ev.request_id,
                created_at=ev.created_at,
            )
        )
    return out


@router.get("/moderation/refusals", response_model=list[AgentRefusalOut])
def list_agent_refusals(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
    reason: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[AgentRefusalOut]:
    """Read-only view onto agent_refusals. P0 #14 promised this viewer at
    the same time it landed the HTML-escape-at-write-time fix; surfacing
    it now in the same admin page as the new API write flags so an admin
    has one place to see both sides of the moderation surface.
    """
    stmt = (
        select(AgentRefusal, Account.email)
        .join(Account, Account.id == AgentRefusal.account_id)
        .order_by(AgentRefusal.created_at.desc())
        .limit(limit)
    )
    if reason:
        stmt = stmt.where(AgentRefusal.reason == reason)
    rows = db.execute(stmt).all()
    return [
        AgentRefusalOut(
            id=r.id,
            account_id=r.account_id,
            account_email=email,
            agent=r.agent,
            reason=r.reason,
            raw_input=r.raw_input,
            classifier_response=r.classifier_response,
            created_at=r.created_at,
        )
        for r, email in rows
    ]


# ── Guardrail feedback loop (moderation labels, 2026-06-16) ─────────────────


class ModerationLabelIn(BaseModel):
    source_type: str = Field(
        pattern=r"^(off_topic_refusal|api_write_flag|output_flag|spend_anomaly)$"
    )
    source_id: UUID
    verdict: str = Field(pattern=r"^(safe|unsafe)$")
    note: str | None = None


class ModerationLabelOut(BaseModel):
    id: UUID
    source_type: str
    source_id: UUID | None
    guardrail: str
    verdict: str
    excerpt: str
    prior_turn: str | None
    account_id: UUID | None
    note: str | None
    reviewed_by: UUID | None
    created_at: datetime


def _label_to_out(label: ModerationLabel) -> ModerationLabelOut:
    return ModerationLabelOut(
        id=label.id,
        source_type=label.source_type,
        source_id=label.source_id,
        guardrail=label.guardrail,
        verdict=label.verdict,
        excerpt=label.excerpt,
        prior_turn=label.prior_turn,
        account_id=label.account_id,
        note=label.note,
        reviewed_by=label.reviewed_by,
        created_at=label.created_at,
    )


@router.post("/moderation/labels", response_model=ModerationLabelOut)
def create_moderation_label(
    body: ModerationLabelIn,
    admin: Account = Depends(require_admin_account),
    db: Session = Depends(get_db),
) -> ModerationLabelOut:
    """Capture an admin's safe/unsafe verdict on a flagged case as guardrail
    training data. Upserts on (source_type, source_id) so re-labelling
    overwrites. Reversible + cheap, so plain admin auth — the gated action is
    the downstream prompt edit (already behind require_recent_admin)."""
    from app.services import moderation_labels as labels

    try:
        label = labels.create_label(
            db,
            source_type=body.source_type,
            source_id=body.source_id,
            verdict=body.verdict,
            reviewed_by=admin.id,
            note=body.note,
        )
    except labels.SourceNotFound:
        raise HTTPException(status_code=404, detail="Flagged source not found") from None
    return _label_to_out(label)


@router.get("/moderation/labels", response_model=list[ModerationLabelOut])
def list_moderation_labels(
    _: UUID = Depends(require_admin),
    db: Session = Depends(get_db),
    guardrail: str | None = None,
    verdict: str | None = None,
    limit: int = Query(default=500, ge=1, le=2000),
) -> list[ModerationLabelOut]:
    """The labelled corpus for the manual tuning loop (docs/05-agents.md):
    filter by guardrail + verdict to pull e.g. topic_classifier false
    positives, then turn them into eval cases + a prompt/regex edit."""
    from app.services import moderation_labels as labels

    return [
        _label_to_out(x)
        for x in labels.list_labels(db, guardrail=guardrail, verdict=verdict, limit=limit)
    ]
