"""Quota model read-side helpers — Phase 2.0 pricing tier foundation.

Pure logic, no DB writes. Phase 2.2 enforcement (TBD) will call these from the
4 LLM-triggering endpoints (job add, tailoring, coach turn, CV upload) and
increment the counter columns on the account row.

Canonical reference: docs/14-pricing.md.

Free-tier limits per calendar month:
- 5 job adds
- 1 tailored application (CV + cover letter)
- 1 coach session with synthesis

CV uploads use a lifetime counter, not a monthly one — see `cv_uploads_used`.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Literal

from app.models.account import Account

QuotaKind = Literal["jobs", "apps", "coach_sessions"]

# Free-tier monthly limits. Paid tiers return math.inf so call sites can
# branch uniformly on the (used, limit) tuple.
_FREE_LIMITS: dict[QuotaKind, int] = {
    "jobs": 5,
    "apps": 1,
    "coach_sessions": 1,
}

# CV upload is a lifetime counter, separate from the monthly model.
_FREE_CV_UPLOAD_LIMIT = 1


def is_free(account: Account) -> bool:
    return account.plan_tier == "free"


def monthly_quota(account: Account, kind: QuotaKind) -> tuple[int, int | float]:
    """Return (used, limit) for a quota kind. Limit is math.inf for paid tiers."""
    used_attr = {
        "jobs": "monthly_jobs_added",
        "apps": "monthly_apps_used",
        "coach_sessions": "monthly_coach_sessions",
    }[kind]
    used: int = getattr(account, used_attr)
    if not is_free(account):
        return (used, math.inf)
    return (used, _FREE_LIMITS[kind])


def cv_uploads_remaining(account: Account) -> int | float:
    """Return remaining lifetime CV uploads. math.inf for paid tiers."""
    if not is_free(account):
        return math.inf
    return max(0, _FREE_CV_UPLOAD_LIMIT - account.cv_uploads_lifetime)


def should_reset_quota(account: Account, now: datetime | None = None) -> bool:
    """True if the monthly_quota_reset_at watermark is in the past.

    Phase 2.2 enforcement will call this at the start of each gated request
    and roll counters back to zero + advance the watermark by one month.
    """
    if account.monthly_quota_reset_at is None:
        return False
    current = now or datetime.now(timezone.utc)
    return account.monthly_quota_reset_at <= current
