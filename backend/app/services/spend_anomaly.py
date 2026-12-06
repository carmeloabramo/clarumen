"""Per-account LLM-spend anomaly detector (Bucket B B8).

Closes the "compromised cookie = silent bill bomb" gap. Today, an attacker
with a leaked session cookie has 24 hours to burn against the per-account
daily cap (`LLM_ACCOUNT_DAILY_BUDGET_CENTS`) before the budget circuit
breaker (`services/budget.py`) refuses the next call. By then the bill is
already incurred. This module fires earlier — inside `_record_usage` after
each LLM call lands — and emits an `auth_events` row when either of two
thresholds trips:

1. **Ratio trip** — 1-hour spend exceeds 3× the prior-23-hour average.
   Catches the "normal user yesterday, attacker today" pattern.
2. **Cap-half trip** — 24-hour spend exceeds 50% of the configured daily
   cap. Catches the slower-burn pattern that's still on track to hit cap.

**Flag-don't-block by design.** Same discipline as `injection_filter`
(input side) and `output_filter` (output side): emit the audit row, let
the caller's response continue. The admin moderation page surfaces the
flags; founder action lever today is "investigate the account + force
logout via `/auth/sessions`" — automation lives in B8's follow-up not in
this ship.

**Debounce: once per account per hour.** Without this, a single sustained
burn would fire 30+ flags an hour and drown the moderation queue. Looking
up the most-recent flag for this account via the existing
`ix_auth_events_account_created` index is sub-millisecond at 100 users
and well within the budget for a per-LLM-call sidecar.

**Sampling gate (cost discipline).** The caller skips this module when
`cost_cents < 1` — that filters out the high-frequency Haiku
safety/topic-classifier calls (sub-cent each, dozens per coach turn). At
~100 users the two SUM queries are negligible, but burning them on a
0.1-cent classifier call is pointless either way.

Pure-function shape outside the DB roundtrip — the trip math
(`_should_flag`) is exposed for direct unit testing without a fixture.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

# `app.services.budget` is imported at module level (not lazily). The
# cycle `agents.__init__ → spend_anomaly → budget → agents.BudgetExceeded`
# is broken at the AGENTS end — `agents/__init__.py::_record_usage`
# imports `spend_anomaly` lazily — so by the time this module loads,
# `app.agents` is already a fully-initialised module and `budget`'s own
# (lazy) `BudgetExceeded` import resolves cleanly. The B24 ADR
# (docs/13-decisions.md, 2026-05-27) makes the case for module-level
# imports absent a genuine cycle.
#
# Import shape note: `from app.services import budget` (not
# `from app.services.budget import _load_config`). The latter would bind
# `_load_config` into this module's namespace at load time, breaking the
# common `monkeypatch.setattr("app.services.budget._load_config", ...)`
# test idiom — patches against the source module wouldn't apply here.
# Going through the module each call preserves the patch-the-source contract.
from app.models.auth_event import AuthEvent
from app.models.usage import LLMUsage, spent_cents
from app.services import budget

log = logging.getLogger(__name__)

# Trip thresholds. Tunable via env vars later if needed; constants today
# match the May 26 UAT assessment line for B8.
_RATIO_MULTIPLIER = 3.0           # 1h spend > 3× prior-23h average
_CAP_FRACTION = 0.5               # 24h spend > 50% of daily cap
_DEBOUNCE_SECONDS = 3600          # one flag per account per hour, max

# Absolute noise floor on the ratio trip, in USD cents of 1-hour spend.
#
# The ratio check is scale-free by construction: 17c against a 1.3c/h baseline
# trips exactly as hard as $170 against $13/h. On 2026-08-22 the first real
# firing in production was $0.17 — arithmetically correct and operationally
# meaningless, and an alert channel that pages on 17 cents is one people learn
# to ignore.
#
# APPLIED ONLY WHEN A DAILY CAP IS CONFIGURED. This is the part that matters.
# The floor trades sensitivity for signal, and that trade is only safe when
# something else catches sustained spend below the floor — which is exactly what
# `cap_50pct` does. But `cap_50pct` is itself guarded on `daily_cap_cents > 0`,
# so with no cap set the ratio check is the ONLY detection in the system. Adding
# an unconditional floor there would open a blind spot with nothing behind it:
# a burn of 49c/hour, forever, silently (~$350/month).
#
# So: no cap → no floor, stay noisy but complete. Cap set → floor applies, and
# anything sustained below it trips the cap branch instead.
_RATIO_FLOOR_CENTS = 50

EVENT_TYPE = "spend_anomaly_flagged"
TripReason = Literal["ratio", "cap_50pct"]


def _should_flag(
    s_1h_cents: int,
    s_24h_cents: int,
    daily_cap_cents: int,
) -> TripReason | None:
    """Pure trip-logic. Returns the first reason that fires, or None.

    Order matters: the ratio check runs first so a "sudden burst on top
    of a slow burn" surfaces as a ratio trip (the more diagnostic label)
    rather than the cap_50pct trip. Caller still receives both numbers
    in the audit meta so the founder can see the full picture.

    The ratio check uses ``(s_24h - s_1h) / 23`` as the prior-23h
    average — accounts with zero history (`s_24h == s_1h`) get a zero
    denominator and are skipped, not crashed on. A user's very first
    LLM call cannot meaningfully ratio-trip; only the cap check can fire.
    """
    prior_23h_cents = s_24h_cents - s_1h_cents
    if prior_23h_cents > 0:
        prior_avg_per_hour = prior_23h_cents / 23.0
        if s_1h_cents > _RATIO_MULTIPLIER * prior_avg_per_hour:
            # Noise floor — see `_RATIO_FLOOR_CENTS`. Suppressed only when a
            # daily cap exists to catch what falls below it.
            suppressed = daily_cap_cents > 0 and s_1h_cents < _RATIO_FLOOR_CENTS
            if not suppressed:
                return "ratio"

    if daily_cap_cents > 0 and s_24h_cents > _CAP_FRACTION * daily_cap_cents:
        return "cap_50pct"

    return None


def check_and_flag(
    db: Session,
    *,
    account_id: UUID,
    request_id: str | None = None,
) -> None:
    """Run the spend windows + trip check. Emit an audit row if tripped.

    Wrapped in a top-level try/except so anomaly logging NEVER blocks or
    fails the caller's response — same defensive shape as
    ``injection_filter.flag`` and ``output_filter.flag``. The caller has
    already returned the LLM response to the user by the time we get here.

    Three DB roundtrips on the happy path (no recent flag → SUMs → no
    trip): one debounce SELECT + two SUM queries. Both SUMs hit
    ``ix_llm_usage_profile`` (account_id, created_at); the debounce hits
    ``ix_auth_events_account_created`` (account_id, created_at). All three
    are sub-millisecond at 100 users.
    """
    try:
        now = datetime.now(UTC)

        # 1. Debounce — if we already flagged this account in the last hour,
        # skip the SUM queries entirely. Sub-millisecond index hit.
        debounce_cutoff = now - timedelta(seconds=_DEBOUNCE_SECONDS)
        recent_flag = db.execute(
            select(AuthEvent.id)
            .where(
                AuthEvent.account_id == account_id,
                AuthEvent.event_type == EVENT_TYPE,
                AuthEvent.created_at > debounce_cutoff,
            )
            .limit(1)
        ).scalar_one_or_none()
        if recent_flag is not None:
            return

        # 2. Spend windows. Both queries against the (account_id, created_at)
        # index. The 1h window is a prefix of the 24h window — we keep them
        # as two queries rather than computing inside Python because Postgres
        # is faster at the SUM than round-tripping every row.
        cutoff_1h = now - timedelta(hours=1)
        cutoff_24h = now - timedelta(hours=24)

        s_1h_cents = db.execute(
            select(func.coalesce(func.sum(spent_cents()), 0))
            .where(
                LLMUsage.account_id == account_id,
                LLMUsage.created_at >= cutoff_1h,
            )
        ).scalar_one() or 0

        s_24h_cents = db.execute(
            select(func.coalesce(func.sum(spent_cents()), 0))
            .where(
                LLMUsage.account_id == account_id,
                LLMUsage.created_at >= cutoff_24h,
            )
        ).scalar_one() or 0

        # 3. Daily cap — same source as budget.check uses. Pull it directly
        # rather than recompute, so a future tier-aware daily cap (Pro vs
        # Free) is automatically reflected here. `budget._load_config` is
        # resolved via the module dict each call (see import block above
        # for the monkeypatch-friendly shape rationale).
        _global_cents, daily_cap_cents = budget._load_config(db)

        # 4. Trip check — pure function, no IO.
        reason = _should_flag(int(s_1h_cents), int(s_24h_cents), int(daily_cap_cents))
        if reason is None:
            return

        # 5. Emit the audit row. Meta carries the full picture so the
        # founder can see both numbers + the cap at trip time. No PII
        # in here — only cost integers + the reason label.
        db.add(
            AuthEvent(
                account_id=account_id,
                event_type=EVENT_TYPE,
                request_id=request_id,
                meta={
                    "trip_reason": reason,
                    "s_1h_cents": int(s_1h_cents),
                    "s_24h_cents": int(s_24h_cents),
                    "daily_cap_cents": int(daily_cap_cents),
                },
            )
        )
        db.commit()

        # 6. Page the founder. AFTER the commit, deliberately: the auth_events
        # row is the durable record and a Resend outage must never cost us the
        # flag. Detection without notification was the gap this closes —
        # `/admin/moderation` only surfaces a flag to someone who happens to
        # open it, and nobody opens it at 3am because they do not know to.
        #
        # Its own try/except, not the outer one. A mail failure here means
        # "flagged, page undelivered" — materially different from "detection
        # failed", and folding them together would make a Resend blip read as
        # a broken detector in the logs.
        #
        # Bounded by the hour-long debounce above: at most one mail per account
        # per hour, no matter how sustained the burn.
        try:
            from app.config import settings as _settings
            from app.services import mailer

            mailer.send_spend_anomaly_alert(
                account_id=str(account_id),
                trip_reason=reason,
                s_1h_cents=int(s_1h_cents),
                s_24h_cents=int(s_24h_cents),
                daily_cap_cents=int(daily_cap_cents),
                base_url=_settings.base_url,
            )
        except Exception:
            log.warning(
                "spend_anomaly flagged account %s (%s) but the page failed to send",
                account_id,
                reason,
                exc_info=True,
            )
    except Exception:
        log.warning(
            "spend_anomaly.check_and_flag failed (non-critical)",
            exc_info=True,
        )
        try:
            db.rollback()
        except Exception:
            pass
