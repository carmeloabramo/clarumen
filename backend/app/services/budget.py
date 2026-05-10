"""LLM spend circuit breaker — checked before every agent call."""
import logging
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

# 0 = no limit. Set in docker-compose environment.
_PROFILE_DAILY_CENTS = int(os.environ.get("LLM_PROFILE_DAILY_BUDGET_CENTS", "0"))
_GLOBAL_DAILY_CENTS = int(os.environ.get("LLM_DAILY_BUDGET_CENTS", "0"))


def check(db: Session, profile_id: UUID) -> None:
    """Raise LLMError if the per-profile or global daily budget is exceeded."""
    if _PROFILE_DAILY_CENTS <= 0 and _GLOBAL_DAILY_CENTS <= 0:
        return

    from app.agents import LLMError
    from app.models.usage import LLMUsage

    since = datetime.now(timezone.utc) - timedelta(days=1)

    if _PROFILE_DAILY_CENTS > 0:
        spent: int = db.execute(
            select(func.coalesce(func.sum(LLMUsage.cost_cents), 0))
            .where(LLMUsage.profile_id == profile_id, LLMUsage.created_at >= since)
        ).scalar() or 0
        if spent >= _PROFILE_DAILY_CENTS:
            raise LLMError(
                f"Daily LLM budget reached for this account "
                f"(${spent / 100:.2f} of ${_PROFILE_DAILY_CENTS / 100:.2f} used today). "
                "Try again tomorrow."
            )

    if _GLOBAL_DAILY_CENTS > 0:
        total: int = db.execute(
            select(func.coalesce(func.sum(LLMUsage.cost_cents), 0))
            .where(LLMUsage.created_at >= since)
        ).scalar() or 0
        if total >= _GLOBAL_DAILY_CENTS:
            log.error("Global daily LLM budget hit: %d cents spent", total)
            raise LLMError(
                "Platform LLM budget reached for today. Please try again tomorrow."
            )
