"""Quota model helpers — Phase 2.0 pricing tier foundation + Bucket B B10.

Two surfaces:

1. **Read-side** (`is_free`, `monthly_quota`, `cv_uploads_remaining`,
   `should_reset_quota`). Pure logic, no DB writes — intended for surfacing
   quota state to the frontend. **Mostly uncalled today** (verified
   2026-08-21): only `is_free` has a caller (`api/mock_interview.py`, for the
   lifetime mock-interview cap). `/auth/me` and `/accounts/me/home-summary` do
   *not* use them — `api/accounts.py` returns `plan_tier` straight off the
   `Account` row. Kept because a real quota-meter UI will need them; documented
   as unused so nobody assumes they are load-bearing.

2. **Write-side** (`reserve_quota`, plus the two atomic primitives
   `_maybe_reset_monthly_quota` and `_atomic_increment_counter`) — Bucket B
   B10. Each side-effect lands in **one** `UPDATE ... RETURNING` statement so
   the row's lock window contains both the read and the write; two concurrent
   POSTs from the same account cannot both observe `counter=limit-1` and both
   succeed.

``reserve_quota`` is **wired** (2026-08-21) at the four metered actions, always
before the LLM dispatch:

- ``POST /jobs``                           → ``jobs``           (api/jobs.py)
- ``POST /jobs/{id}/tailor``               → ``apps``           (api/jobs.py)
- ``POST /coach/sessions/{id}/synthesize`` → ``coach_sessions`` (api/coach.py)
- ``POST /career-base/import/file``        → ``cv_uploads``     (api/career_base.py)
- ``POST /career-base/import/text``        → ``cv_uploads``     (api/career_base.py)
- ``POST /coach/sessions/{id}/message``   → ``coach_turns``    (api/coach.py)
- ``POST /jobs/{id}/mock-interview/start`` → ``mock_interviews`` (api/mock_interview.py)

The coach gate is on **synthesis**, not on each message: a free user converses
freely and spends the unit when they ask for the synthesis. Reserving before
(not after) the LLM call is intentional: abandoned sessions still consume quota
— same rationale as the mock-interview counter (docs/09-roadmap.md Phase
1.5.z.2). On LLM failure the caller's transaction rolls back and the increment
unwinds with it.

``tests/test_quota_wiring.py`` guards the wiring itself, not just the maths. The
failure mode this module actually had was **disconnection** — every helper below
was correct and green in unit tests for the whole period nothing called them.

Canonical reference: docs/14-pricing.md.

Free-tier limits are **lifetime** allowances since migration 0197 (they were
calendar-month counters before). The code defaults are `_FREE_LIMITS` below;
admins override them in Admin -> Settings (`platform_config.free_limits`,
migration 0209), read through `free_limits(db)`. The `monthly_*` names and the
`monthly_quota_reset_at` column are kept from the monthly era; nothing resets
the counters today. The legacy `cv_uploads_lifetime` column (0092) is a
historical record only.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.account import Account

QuotaKind = Literal[
    "jobs", "apps", "coach_sessions", "cv_uploads", "coach_turns", "mock_interviews"
]

# Paid tiers return math.inf so call sites can branch uniformly on the
# (used, limit) tuple.
#: Free-tier allowances. **LIFETIME, not monthly, since migration 0197** — a
#: non-converting free user otherwise costs $2.93-4.47 every month indefinitely,
#: which is cost of goods on a non-customer rather than acquisition cost. Granted
#: once, the same allowance costs ~$2.10-3.10 total.
#:
#: `jobs` dropped 10 -> 3 because it is where ~70% of free cost sits: `assessor`
#: fires on every add at a measured $0.087-0.100/call (4.3-5x its old estimate)
#: and runs on Sonnet, the model with the worst hidden-cache ratio.
#:
#: The absolute generosity is otherwise unchanged: a new account still gets a
#: full coach session WITH synthesis, a tailored CV, and a CV import. The demo
#: does not shrink; it just is not re-granted every month.
_FREE_LIMITS: dict[QuotaKind, int] = {
    "jobs": 3,
    "apps": 1,
    "coach_sessions": 1,
    "cv_uploads": 1,
    "coach_turns": 20,
    # Counter since 0097; lifetime from the start. Gated through
    # `reserve_quota` (not a hard-coded constant) so admins can change it.
    "mock_interviews": 1,
}



def free_limits(db: Session) -> dict[QuotaKind, int]:
    """Effective free-tier allowances: `_FREE_LIMITS` overlaid with the admin
    overrides in `platform_config.free_limits` (migration 0209, edited in
    Admin -> Settings). Unknown keys and non-integer or negative values in the
    override are ignored, so a bad row can't lift a gate."""
    from app.models.platform import PlatformConfig

    out = dict(_FREE_LIMITS)
    cfg = db.get(PlatformConfig, 1)
    raw = getattr(cfg, "free_limits", None) if cfg is not None else None
    if isinstance(raw, dict):
        for kind, value in raw.items():
            valid = isinstance(value, int) and not isinstance(value, bool) and value >= 0
            if kind in out and valid:
                out[kind] = value  # type: ignore[index]
    return out


_USED_ATTR: dict[QuotaKind, str] = {
    "jobs": "lifetime_jobs_added",
    "apps": "lifetime_apps_used",
    "coach_sessions": "lifetime_coach_sessions",
    "cv_uploads": "lifetime_cv_uploads",
    "coach_turns": "lifetime_coach_turns",
    "mock_interviews": "lifetime_mock_interviews",
}

# Maps QuotaKind to the DB column name. Identical to _USED_ATTR today but
# kept as a separate dict because the column name is the write-side identity
# (interpolated into SQL) while _USED_ATTR is the ORM attribute name (read via
# getattr). Decoupling them lets the model rename one without silently breaking
# the other — a class of drift the cascade test pattern catches elsewhere.
_COLUMN_BY_KIND: dict[QuotaKind, str] = {
    "jobs": "lifetime_jobs_added",
    "apps": "lifetime_apps_used",
    "coach_sessions": "lifetime_coach_sessions",
    "cv_uploads": "lifetime_cv_uploads",
    "coach_turns": "lifetime_coach_turns",
    "mock_interviews": "lifetime_mock_interviews",
}


class QuotaExceeded(Exception):
    """Raised by ``reserve_quota`` when the free-tier limit is reached.

    The API layer translates this to a **402 with a structured body** —
    ``HTTPException(402, detail=deps._quota_detail(e))``, which renders
    ``{code: "quota_exceeded", kind, used, limit, message}``.

    The ``code`` is load-bearing. Two unrelated conditions return 402: an
    account not in good standing (a suspension) and a free-tier quota trip (an
    upgrade prompt). They need different UI, so **clients branch on the code,
    never on the status** — see ``frontend/src/lib/quotaErrors.ts``.

    Translation happens at the call site so this module stays framework-free
    (tests/services/test_quotas.py has no FastAPI dependency).
    """

    def __init__(self, kind: QuotaKind, used: int, limit: int) -> None:
        self.kind = kind
        self.used = used
        self.limit = limit
        super().__init__(f"Quota exceeded for {kind}: {used}/{limit}")


def is_free(account: Account) -> bool:
    """True when this account is subject to free-tier limits.

    ``billing_exempt`` short-circuits here rather than at each gate, and that
    placement is the point: every quota check and every tier gate already routes
    through this function, so a comp account cannot be accidentally metered by a
    gate someone adds later. Checking the flag per-endpoint is how it drifts.

    An exempt account is NOT "free" — it has full entitlements and simply never
    pays for them. Migration 0196.
    """
    if account.billing_exempt:
        return False
    # Admins have no limits (owner decision, 2026-12-07): full entitlements,
    # like a comp account, without needing the flag set on them.
    if getattr(account, "is_admin", False) is True:
        return False
    return account.plan_tier == "free"


def monthly_quota(
    account: Account,
    kind: QuotaKind,
    limits: dict[QuotaKind, int] | None = None,
) -> tuple[int, int | float]:
    """Return (used, limit) for a quota kind. Limit is math.inf for paid tiers.

    Pass `limits=free_limits(db)` to honour the admin overrides; without it the
    code defaults apply."""
    used: int = getattr(account, _USED_ATTR[kind])
    if not is_free(account):
        return (used, math.inf)
    return (used, (limits or _FREE_LIMITS)[kind])


def cv_uploads_remaining(account: Account) -> int | float:
    """Return remaining CV uploads this calendar month. math.inf for paid tiers.

    Post-Bucket-A A21: reads `lifetime_cv_uploads` (calendar-month counter), not
    `cv_uploads_lifetime` (kept on the model for historical interest only).
    """
    if not is_free(account):
        return math.inf
    used, limit = monthly_quota(account, "cv_uploads")
    return max(0, limit - used)


def should_reset_quota(account: Account, now: datetime | None = None) -> bool:
    """True if the monthly_quota_reset_at watermark is in the past.

    Read-only probe, **not** the enforcement path. ``reserve_quota`` does its
    own window roll via ``_maybe_reset_monthly_quota``, which folds the same
    test into the ``UPDATE ... WHERE`` guard so the check and the reset share
    one lock window — a read-then-write split here would be racy. Use this only
    to *display* whether the window has rolled; never to decide whether to
    reset it.
    """
    if account.monthly_quota_reset_at is None:
        return False
    current = now or datetime.now(UTC)
    return account.monthly_quota_reset_at <= current


# ── Write-side primitives (Bucket B B10) ──────────────────────────────


def _advance_one_calendar_month(dt: datetime) -> datetime:
    """Return ``dt`` advanced by exactly one calendar month.

    Day-overflow rule: Jan 31 + 1 month → Feb 28 (or 29 in a leap year);
    Mar 31 → Apr 30. Snaps to the last valid day of the target month rather
    than crossing into a later month. Matches the way most billing systems
    handle "1 month later" so the watermark stays anchored to the day of the
    user's first quota use rather than drifting forward.
    """
    if dt.month == 12:
        year, month = dt.year + 1, 1
    else:
        year, month = dt.year, dt.month + 1
    day = dt.day
    while day > 28:
        try:
            return dt.replace(year=year, month=month, day=day)
        except ValueError:
            day -= 1
    return dt.replace(year=year, month=month, day=day)


def _maybe_reset_monthly_quota(
    db: Session, aid: UUID, *, now: datetime | None = None
) -> datetime | None:
    """Atomically reset all four monthly counters if the watermark is in the past.

    Single ``UPDATE ... RETURNING`` with a WHERE-clause guard on the watermark:
    if two concurrent requests both observe an expired watermark, only the
    first UPDATE matches and resets; the second sees the freshly-advanced
    watermark and matches zero rows. No risk of zeroing a counter another
    request just incremented in the new window.

    First-ever reservation (``monthly_quota_reset_at IS NULL``): also matches
    and seeds the watermark + zeros the counters (which are already zero from
    the column default, but the watermark advance is the important effect).

    Returns the new watermark on success, or ``None`` when the WHERE clause
    didn't match (watermark already advanced by another request, or in the
    future) — that's a no-op, not an error.
    """
    current = now or datetime.now(UTC)
    next_window = _advance_one_calendar_month(current)
    result = db.execute(
        text(
            """
            UPDATE accounts
            SET lifetime_jobs_added = 0,
                lifetime_apps_used = 0,
                lifetime_coach_sessions = 0,
                lifetime_cv_uploads = 0,
                monthly_quota_reset_at = :next_window
            WHERE id = :aid
              AND (monthly_quota_reset_at IS NULL
                   OR monthly_quota_reset_at <= :now)
            RETURNING monthly_quota_reset_at
            """
        ),
        {"aid": aid, "now": current, "next_window": next_window},
    )
    row = result.first()
    return row[0] if row is not None else None


def _atomic_increment_counter(
    db: Session, aid: UUID, kind: QuotaKind, *, limit: int | None
) -> int:
    """Atomically increment one counter, optionally guarded by a limit.

    ``limit=None`` skips the guard (paid tiers) but keeps the same
    single-statement UPDATE so the row lock still holds. ``limit=N`` adds
    ``AND counter < N`` to the WHERE clause; a row count of 0 means the guard
    fired — raise ``QuotaExceeded`` with the limit echoed back.

    Returns the new counter value on success.

    Note: the column name is interpolated into the SQL string (not a bind
    parameter) because Postgres won't accept a parameter in the SET / WHERE
    position. Safe here because ``_COLUMN_BY_KIND`` is a closed dict keyed by
    the ``QuotaKind`` Literal — every value is a hard-coded identifier,
    never user input.
    """
    column = _COLUMN_BY_KIND[kind]
    if limit is None:
        sql = text(
            f"""
            UPDATE accounts
            SET {column} = {column} + 1
            WHERE id = :aid
            RETURNING {column}
            """
        )
        params: dict[str, object] = {"aid": aid}
    else:
        sql = text(
            f"""
            UPDATE accounts
            SET {column} = {column} + 1
            WHERE id = :aid AND {column} < :limit
            RETURNING {column}
            """
        )
        params = {"aid": aid, "limit": limit}
    result = db.execute(sql, params)
    row = result.first()
    if row is None:
        # Either the account is gone (shouldn't happen — caller already
        # authenticated) or the limit guard tripped. We need the current
        # value for the QuotaExceeded message; read it back. A separate
        # SELECT after a failed UPDATE is acceptable: it's the cold path.
        used_row = db.execute(
            text(f"SELECT {column} FROM accounts WHERE id = :aid"),
            {"aid": aid},
        ).first()
        used = used_row[0] if used_row is not None else 0
        # B18 funnel event. Emit only on the limit-guard trip (limit is set),
        # not when the account row is missing — the latter is a 500-class bug,
        # not a user-funnel signal. Emitting at the helper level means every
        # future Phase 2.2 / C18 caller picks the event up without extra wiring.
        if limit is not None and used_row is not None:
            from app.services.analytics import track
            track(
                "quota_exceeded",
                account_id=aid,
                properties={"kind": kind, "used": used, "limit": limit},
            )
        raise QuotaExceeded(kind, used=used, limit=limit or 0)
    return int(row[0])


def reserve_quota(
    db: Session,
    aid: UUID,
    kind: QuotaKind,
    *,
    account: Account,
    now: datetime | None = None,
) -> int:
    """Atomically claim one unit of a lifetime free-tier allowance.

    Returns the new counter value on success. Raises ``QuotaExceeded`` if the
    free-tier limit is already reached; paid tiers skip the limit guard.

    The caller commits or rolls back the surrounding transaction. On rollback
    (e.g. the LLM call raises after ``reserve_quota`` succeeds) the increment
    is undone with the transaction.

    The **account row** is passed in rather than a bare tier string, and rather
    than re-read from the DB — the caller decides freshness (at the FastAPI
    layer ``current_account`` already loaded it), but entitlement is resolved
    here through ``is_free``.

    That is deliberate and was a bug once: this function previously took
    ``plan_tier: str`` and compared it to ``"free"`` directly, which silently
    bypassed ``billing_exempt`` — a comp account sits at ``plan_tier='free'``
    by design, so it passed every FEATURE gate (which routes through
    ``require_plan``) while still being METERED at free limits. Taking the row
    makes the bypass unrepresentable rather than merely discouraged.
    """
    # No reset call since 0197: free allowances are LIFETIME, so there is no
    # window to roll. `_maybe_reset_monthly_quota` and `should_reset_quota` are
    # kept for the revert path and have no callers.
    limit: int | None = free_limits(db)[kind] if is_free(account) else None
    return _atomic_increment_counter(db, aid, kind, limit=limit)
