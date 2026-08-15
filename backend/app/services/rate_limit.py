"""Postgres-backed shared rate limiters (A5, cloud migration).

Two flavours, both now counting in the ``rate_limit_counters`` table so a cap
holds across every web + worker process (was per-process in-memory deques,
which let N workers each grant the full quota independently):

1. ``check(account_id)`` — per-account LLM-call cap (10/min). Used on every
   LLM-triggering endpoint.
2. ``check_keyed(scope, key, max_calls, window_seconds)`` — generic per-key
   cap: auth email/IP spray (mailbox-bomb + enumeration, security audit P0 #8),
   upgrade-click spam, heavy-LLM caps.

**Fixed-window counter, not the old sliding-window log.** One atomic upsert per
call — ``INSERT … ON CONFLICT … DO UPDATE … RETURNING count`` — which is a
single statement, so concurrent processes serialise on the row and never
double-count. A fixed window can admit up to 2×max across a boundary; that is an
accepted trade for O(1) rows and one round-trip, and the caps have headroom for
it. Stale rows are reaped by the daily retention job via ``sweep_expired``.

The counter commits on its own short-lived session: "this call happened at T" is
true regardless of whether the surrounding request later rolls back — the same
posture as the ``last_seen_at`` debounce, and it avoids threading a Session
through ~30 call sites. A DB error propagates (fail-closed): the app needs
Postgres for everything else anyway, and silently allowing an uncounted call
would defeat the auth-spray protection.
"""

from __future__ import annotations

import os
import time
from uuid import UUID

from fastapi import HTTPException, Request, status
from sqlalchemy import text

from app.db import SessionLocal

WINDOW_SECONDS = 60
MAX_CALLS = 10

# Portable UPSERT: `ON CONFLICT … DO UPDATE … RETURNING` runs on both Postgres
# and SQLite (the unit-test DB), so the same statement covers prod and tests.
_UPSERT = text(
    """
    INSERT INTO rate_limit_counters (scope, key, window_start, count)
    VALUES (:scope, :key, :window_start, 1)
    ON CONFLICT (scope, key, window_start)
    DO UPDATE SET count = rate_limit_counters.count + 1
    RETURNING count
    """
)


def _now() -> int:
    """Wall-clock epoch seconds. Wrapped so tests can pin the window; the
    window boundary must agree across processes, so `time.monotonic` (per-
    process origin) would not do here — only wall clock is shared."""
    return int(time.time())


def _bump(scope: str, key: str, window_seconds: int) -> int:
    """Atomically increment the current window's counter, return the new count."""
    now = _now()
    window_start = now - (now % window_seconds)
    with SessionLocal() as session:
        count = session.execute(
            _UPSERT, {"scope": scope, "key": key, "window_start": window_start}
        ).scalar_one()
        session.commit()
    return int(count)


def check(account_id: UUID) -> None:
    """Per-account LLM-call cap: ``MAX_CALLS`` per ``WINDOW_SECONDS``."""
    if _bump("llm_calls", str(account_id), WINDOW_SECONDS) > MAX_CALLS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit: {MAX_CALLS} LLM calls/minute. Wait a moment.",
        )


def check_keyed(
    scope: str,
    key: str,
    max_calls: int,
    window_seconds: int,
    *,
    detail: str = "Too many requests. Please try again later.",
) -> None:
    """Per-key fixed-window rate limit. ``scope`` namespaces the buckets so e.g.
    ("auth_email", "alice@x.com") and ("auth_ip", "1.2.3.4") don't collide.
    Raises HTTPException 429 on cap. Failing silently is not an option for auth —
    burn the bucket cleanly."""
    if _bump(scope, key, window_seconds) > max_calls:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
        )


def sweep_expired(session, *, older_than_seconds: int = WINDOW_SECONDS * 60) -> int:
    """Delete counter rows whose window ended more than ``older_than_seconds``
    ago. Wired into the daily retention job (A7). The default (3600s) safely
    exceeds the longest window any caller uses (also 3600s), so no live bucket
    is ever dropped. Returns the number of rows deleted."""
    cutoff = _now() - older_than_seconds
    result = session.execute(
        text("DELETE FROM rate_limit_counters WHERE window_start < :cutoff"),
        {"cutoff": cutoff},
    )
    return result.rowcount or 0


# CF-Connecting-IP is only trustworthy when the app is ACTUALLY behind
# Cloudflare (CF strips + re-sets the header at the edge). In any other
# deployment path (local dev, a direct deploy, staging without the WAF) an
# attacker can pass this header themselves and pin the rate-limit bucket to an
# arbitrary value, defeating the per-IP cap. Default `false`; production sets
# `TRUST_CF_CONNECTING_IP=true` after confirming the CF proxy is enforced
# (Render is fronted by Cloudflare in the cloud target — see workstream B).
_TRUST_CF_CONNECTING_IP = os.environ.get("TRUST_CF_CONNECTING_IP", "").lower() in (
    "1", "true", "yes",
)


def client_ip(request: Request) -> str:
    """Extract the client IP from forwarding headers, falling back to the
    socket peer. Trust order, when `TRUST_CF_CONNECTING_IP=true`:
    CF-Connecting-IP → X-Forwarded-For → request.client.host. When the
    env flag is unset/false (default), CF-Connecting-IP is ignored — an
    attacker on a non-CF deployment could otherwise spoof it. X-Forwarded-
    For is the standards-track fallback; request.client.host is the direct
    peer (which is Cloudflare / the Render proxy in production, not the user's
    IP)."""
    if _TRUST_CF_CONNECTING_IP:
        cf = request.headers.get("cf-connecting-ip", "").strip()
        if cf:
            return cf
    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        # First IP in the chain is the originating client per RFC 7239.
        return xff.split(",")[0].strip()
    if request.client is not None:
        return request.client.host
    return "unknown"
