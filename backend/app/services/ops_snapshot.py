"""DB-derived operational figures, shared by `/admin/health` and the nightly
ops digest (`services/ops_digest.py`).

Moved out of `api/admin.py::admin_health` so the page and the email cannot
drift apart: both read this one function. Only shared database state lives
here. Process-local values (classifier fail-open counters, credentials, the
resolved model, the database ping) stay in the endpoint, because the cron
process that sends the digest cannot see the api process's memory.

Every figure is a read-only aggregate. Money is integer cents. "24h" means a
rolling 24 hours, the same window `services/budget.py` enforces.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.assessment_queue import AssessmentQueue
from app.models.coach_session import CoachSession
from app.models.platform import PlatformConfig
from app.models.refusal import AgentRefusal
from app.models.usage import LLMUsage, sum_spent_cents

# Days of trailing spend the month-end projection uses as its run rate.
RATE_WINDOW_DAYS = 7


def month_bounds(now: datetime) -> tuple[datetime, datetime]:
    """Start of `now`'s calendar month and of the next one, in `now`'s timezone
    (UTC for every caller here)."""
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return start, nxt


def project_month(mtd_cents: int, trailing_cents: int, now: datetime) -> int:
    """Month-end spend: what is already spent plus the trailing-7-day daily rate
    over the time left in the month.

    Replaces mtd x days_in_month / elapsed (#217 review): that read low on the
    1st, when the nightly digest sees about an hour of the month, and blew a
    single early spike up across the whole month. Never below `mtd_cents`.
    """
    _start, nxt = month_bounds(now)
    remaining_days = max((nxt - now).total_seconds() / 86400, 0.0)
    daily_rate = trailing_cents / RATE_WINDOW_DAYS
    return int(round(mtd_cents + daily_rate * remaining_days))


def collect(db: Session, now: datetime | None = None) -> dict[str, Any]:
    """Return the shared health figures as a JSON-ready dict."""
    from app.models.auth_event import AuthEvent

    now = now or datetime.now(UTC)
    since_24h = now - timedelta(days=1)
    since_7d = now - timedelta(days=7)
    since_1h = now - timedelta(hours=1)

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
    # Free-tier daily cap (0282): None means it follows the account cap.
    free_budget_cents = cfg.free_account_daily_budget_cents if cfg else None
    # ── Paid 30-day allowance (0283) ────────────────────────────────────
    # How many paid/comp accounts are near or at their allowance. Few such
    # accounts exist, so one status read each is fine.
    paid_allowance_cents = (cfg.paid_monthly_allowance_cents or 0) if cfg else 0
    allowance_running_low = 0
    allowance_reached = 0
    if paid_allowance_cents > 0:
        from app.services import budget
        from app.services.quotas import is_free

        paid_accounts = db.execute(
            select(Account).where(
                (Account.plan_tier != "free") | (Account.billing_exempt.is_(True))
            )
        ).scalars().all()
        for acct in paid_accounts:
            if is_free(acct):
                continue
            st = budget.allowance_status(db, acct, now)
            if st and st["reached"]:
                allowance_reached += 1
            elif st and st["running_low"]:
                allowance_running_low += 1
    # ── Month to date (calendar month, UTC) ─────────────────────────────
    # A view, not a limit: the daily caps enforce, this shows the trend.
    month_start, _next = month_bounds(now)
    spend_mtd_cents = int(
        db.execute(
            select(func.coalesce(sum_spent_cents(), 0)).where(
                LLMUsage.created_at >= month_start
            )
        ).scalar()
        or 0
    )
    # The run rate comes from the trailing 7 days, across the month boundary,
    # so the projection is sensible on the 1st and one spike is diluted.
    spend_7d_cents = int(
        db.execute(
            select(func.coalesce(sum_spent_cents(), 0)).where(
                LLMUsage.created_at >= now - timedelta(days=RATE_WINDOW_DAYS)
            )
        ).scalar()
        or 0
    )
    spend_projected_cents = project_month(spend_mtd_cents, spend_7d_cents, now)
    monthly_budget_cents = (cfg.global_monthly_budget_cents or 0) if cfg else 0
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
    # Free accounts that reached their daily AI limit in the last 24h. Real
    # free use cannot get there (the lifetime allowances run out first), so a
    # hit points to a script. Replaced the spend-anomaly detector (2026-12-07).
    free_cap = free_budget_cents if free_budget_cents is not None else account_budget_cents
    free_at_daily_limit_24h = 0
    if free_cap and free_cap > 0:
        from app.models.usage import spent_cents

        per_account = (
            select(LLMUsage.account_id)
            .where(LLMUsage.created_at >= since_24h)
            .group_by(LLMUsage.account_id)
            .having(func.sum(spent_cents()) >= free_cap)
            .subquery()
        )
        free_at_daily_limit_24h = int(
            db.execute(
                select(func.count())
                .select_from(Account)
                .join(per_account, per_account.c.account_id == Account.id)
                .where(
                    Account.plan_tier == "free",
                    Account.billing_exempt.is_(False),
                    Account.is_admin.is_(False),
                    Account.is_demo.is_(False),
                )
            ).scalar()
            or 0
        )
    agent_refusals_24h = (
        db.execute(
            select(func.count())
            .select_from(AgentRefusal)
            .where(AgentRefusal.created_at >= since_24h)
        ).scalar()
        or 0
    )

    return {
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
        "free_account_daily_budget_cents": (
            int(free_budget_cents) if free_budget_cents is not None else None
        ),
        "spend_month_to_date_cents": spend_mtd_cents,
        "spend_month_projected_cents": spend_projected_cents,
        "monthly_budget_cents": int(monthly_budget_cents),
        "paid_allowance_cents": int(paid_allowance_cents),
        "paid_allowance_running_low": allowance_running_low,
        "paid_allowance_reached": allowance_reached,
        "top_model_today": top_model_today,
        "active_users_24h": int(active_users_24h),
        "active_users_7d": int(active_users_7d),
        "assessments_24h": int(assessments_24h),
        "coach_sessions_24h": int(coach_sessions_24h),
        "free_at_daily_limit_24h": free_at_daily_limit_24h,
        "last_backup_at": last_backup_at.isoformat() if last_backup_at else None,
        "last_backup_age_h": backup_age_h,
        "last_backup_bytes": last_backup_bytes,
        "last_backup_error": last_backup_error,
        "output_flags_24h": output_flags_24h,
        "agent_refusals_24h": int(agent_refusals_24h),
    }
