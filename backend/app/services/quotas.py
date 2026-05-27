"""Quota model read-side helpers — Phase 2.0 pricing tier foundation.

Pure logic, no DB writes. Phase 2.2 enforcement (TBD) will call these from the
4 LLM-triggering endpoints (job add, tailoring, coach turn, CV upload) and
increment the counter columns on the account row.

Canonical reference: docs/14-pricing.md.

Free-tier limits per calendar month (post-Bucket-A A21):
- 10 job adds
- 1 tailored application (CV + cover letter)
- 1 coach session with synthesis
- 1 CV upload parse

All four are calendar-month counters. The legacy `cv_uploads_lifetime` column
(added in 0092) stays on the model as a historical record but no longer drives
gating — see migration `0093_quota_cv_uploads_monthly`.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Literal

from app.models.account import Account

QuotaKind = Literal["jobs", "apps", "coach_sessions", "cv_uploads"]

# Free-tier monthly limits. Paid tiers return math.inf so call sites can
# branch uniformly on the (used, limit) tuple.
_FREE_LIMITS: dict[QuotaKind, int] = {
    "jobs": 10,
    "apps": 1,
    "coach_sessions": 1,
    "cv_uploads": 1,
}

_USED_ATTR: dict[QuotaKind, str] = {
    "jobs": "monthly_jobs_added",
    "apps": "monthly_apps_used",
    "coach_sessions": "monthly_coach_sessions",
    "cv_uploads": "monthly_cv_uploads",
}


def is_free(account: Account) -> bool:
    return account.plan_tier == "free"


def monthly_quota(account: Account, kind: QuotaKind) -> tuple[int, int | float]:
    """Return (used, limit) for a quota kind. Limit is math.inf for paid tiers."""
    used: int = getattr(account, _USED_ATTR[kind])
    if not is_free(account):
        return (used, math.inf)
    return (used, _FREE_LIMITS[kind])


def cv_uploads_remaining(account: Account) -> int | float:
    """Return remaining CV uploads this calendar month. math.inf for paid tiers.

    Post-Bucket-A A21: reads `monthly_cv_uploads` (calendar-month counter), not
    `cv_uploads_lifetime` (kept on the model for historical interest only).
    """
    if not is_free(account):
        return math.inf
    used, limit = monthly_quota(account, "cv_uploads")
    return max(0, limit - used)


def should_reset_quota(account: Account, now: datetime | None = None) -> bool:
    """True if the monthly_quota_reset_at watermark is in the past.

    Phase 2.2 enforcement will call this at the start of each gated request
    and roll counters back to zero + advance the watermark by one month.
    """
    if account.monthly_quota_reset_at is None:
        return False
    current = now or datetime.now(timezone.utc)
    return account.monthly_quota_reset_at <= current
