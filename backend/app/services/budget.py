"""LLM spend circuit breaker — checked before every agent call."""
import logging
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

# Cache DB config for 60s so we don't hit the DB on every single LLM call.
_cfg_cache: tuple[int, int, float] | None = None  # (global, account, fetched_at)
# Free-tier daily cap (migration 0282), cached alongside. None = same as account.
_free_cache: tuple[int | None, float] | None = None
_CFG_TTL = 60.0


def _load_config(db: Session) -> tuple[int, int]:
    """Return (global_daily_cents, account_daily_cents) from platform_config.

    The DB row is authoritative — admins manage these in /admin/settings. A value
    of 0 means "no limit". The old LLM_*_BUDGET_CENTS env vars are bootstrap-only:
    migration 0115 seeds them into the DB once and they are ignored at runtime.
    """
    global _cfg_cache
    now = time.monotonic()
    if _cfg_cache and now - _cfg_cache[2] < _CFG_TTL:
        return _cfg_cache[0], _cfg_cache[1]

    from app.models.platform import PlatformConfig
    row = db.get(PlatformConfig, 1)
    g = row.global_daily_budget_cents if row else 0
    a = row.account_daily_budget_cents if row else 0
    _cfg_cache = (g, a, now)
    return g, a


def _load_free_cap(db: Session) -> int | None:
    """Daily cap for free accounts, or None when it follows the account cap."""
    global _free_cache
    now = time.monotonic()
    if _free_cache and now - _free_cache[1] < _CFG_TTL:
        return _free_cache[0]

    from app.models.platform import PlatformConfig
    row = db.get(PlatformConfig, 1)
    f = row.free_account_daily_budget_cents if row else None
    _free_cache = (f, now)
    return f


def bust_cache() -> None:
    """Call after admin updates config so next call reloads immediately."""
    global _cfg_cache, _free_cache
    _cfg_cache = None
    _free_cache = None


def daily_cap_for(db: Session, account_id: UUID, account_cents: int | None = None) -> int:
    """The daily cap that applies to this account, in cents (0 = no limit).

    Free accounts use the free cap when one is set (migration 0282); everyone
    else, and free accounts when it is unset, use the account cap. Demo
    accounts are then held to DEMO_DAILY_BUDGET_CENTS at most. Shared by
    `check` and the spend-anomaly detector so both see the same number.
    """
    if account_cents is None:
        account_cents = _load_config(db)[1]
    from app.models.account import Account
    from app.services.demo import DEMO_DAILY_BUDGET_CENTS
    from app.services.quotas import is_free

    acct = db.get(Account, account_id)
    if acct is not None and is_free(acct):
        free_cents = _load_free_cap(db)
        if free_cents is not None:
            account_cents = free_cents
    if getattr(acct, "is_demo", False) is True:
        account_cents = (
            min(account_cents, DEMO_DAILY_BUDGET_CENTS)
            if account_cents > 0 else DEMO_DAILY_BUDGET_CENTS
        )
    return account_cents


def check(db: Session, account_id: UUID) -> None:
    """Raise BudgetExceeded if the per-account or global daily budget is exceeded."""
    global_cents, account_cents = _load_config(db)
    # Tier-aware (free vs everyone else, 0282) and demo-fenced: a sample
    # account gets a small fixed ceiling so a demo left open cannot run up spend.
    account_cents = daily_cap_for(db, account_id, account_cents)
    if global_cents <= 0 and account_cents <= 0:
        return

    from app.agents import BudgetExceeded
    from app.models.usage import LLMUsage, spent_cents

    since = datetime.now(UTC) - timedelta(days=1)

    if account_cents > 0:
        spent = db.execute(
            select(func.coalesce(func.sum(spent_cents()), 0))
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
        total = db.execute(
            select(func.coalesce(func.sum(spent_cents()), 0))
            .where(LLMUsage.created_at >= since)
        ).scalar() or 0
        if total >= global_cents:
            log.error("Global daily LLM budget hit: %.2f cents spent", total)
            raise BudgetExceeded(
                "global",
                "Platform LLM budget reached for today. Please try again tomorrow.",
            )
