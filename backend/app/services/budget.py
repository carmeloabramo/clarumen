"""LLM spend circuit breaker — checked before every agent call."""
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

# Env-var fallbacks (used when DB row is 0 / table not yet seeded).
_ENV_ACCOUNT_CENTS = int(
    os.environ.get(
        "LLM_ACCOUNT_DAILY_BUDGET_CENTS",
        os.environ.get("LLM_PROFILE_DAILY_BUDGET_CENTS", "0"),
    )
)
_ENV_GLOBAL_CENTS = int(os.environ.get("LLM_DAILY_BUDGET_CENTS", "0"))

# Cache DB config for 60s so we don't hit the DB on every single LLM call.
_cfg_cache: tuple[int, int, float] | None = None  # (global, account, fetched_at)
_CFG_TTL = 60.0


def _load_config(db: Session) -> tuple[int, int]:
    """Return (global_daily_cents, account_daily_cents), preferring DB over env vars."""
    global _cfg_cache
    now = time.monotonic()
    if _cfg_cache and now - _cfg_cache[2] < _CFG_TTL:
        return _cfg_cache[0], _cfg_cache[1]

    from app.models.platform import PlatformConfig
    row = db.get(PlatformConfig, 1)
    g = (row.global_daily_budget_cents if row else 0) or _ENV_GLOBAL_CENTS
    a = (row.account_daily_budget_cents if row else 0) or _ENV_ACCOUNT_CENTS
    _cfg_cache = (g, a, now)
    return g, a


def bust_cache() -> None:
    """Call after admin updates config so next call reloads immediately."""
    global _cfg_cache
    _cfg_cache = None


def check(db: Session, account_id: UUID) -> None:
    """Raise BudgetExceeded if the per-account or global daily budget is exceeded."""
    global_cents, account_cents = _load_config(db)
    if global_cents <= 0 and account_cents <= 0:
        return

    from app.agents import BudgetExceeded
    from app.models.usage import LLMUsage

    since = datetime.now(timezone.utc) - timedelta(days=1)

    if account_cents > 0:
        spent: int = db.execute(
            select(func.coalesce(func.sum(LLMUsage.cost_cents), 0))
            .where(LLMUsage.account_id == account_id, LLMUsage.created_at >= since)
        ).scalar() or 0
        if spent >= account_cents:
            raise BudgetExceeded(
                "account",
                f"Daily LLM budget reached for this account "
                f"(${spent / 100:.2f} of ${account_cents / 100:.2f} used today). "
                "Try again tomorrow.",
            )

    if global_cents > 0:
        total: int = db.execute(
            select(func.coalesce(func.sum(LLMUsage.cost_cents), 0))
            .where(LLMUsage.created_at >= since)
        ).scalar() or 0
        if total >= global_cents:
            log.error("Global daily LLM budget hit: %d cents spent", total)
            raise BudgetExceeded(
                "global",
                "Platform LLM budget reached for today. Please try again tomorrow.",
            )
