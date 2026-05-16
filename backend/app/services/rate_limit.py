"""In-memory rate limiters.

Two flavours:

1. `check(account_id)` — per-account LLM call cap (10/min). Used inside the
   authenticated path on every `agents.__init__.call`.

2. `check_keyed(scope, key, max_calls, window_seconds)` — generic per-key
   cap, used by `/auth/request` to rate-limit by email + IP. Closes the
   mailbox-bomb + account-enumeration-via-timing vector flagged in the
   pre-launch security audit (P0 #8).

Both limiters are in-memory and per-worker. Acceptable for FF launch (single
uvicorn worker on TrueNAS) but must move to Redis / Upstash before scaling
past one worker on Fly. Tracked in `docs/12-cloud-migration-checklist.md`.
"""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from threading import Lock
from uuid import UUID

from fastapi import HTTPException, Request, status

WINDOW_SECONDS = 60
MAX_CALLS = 10

_buckets: dict[UUID, deque[float]] = defaultdict(deque)
_keyed_buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_lock = Lock()


def check(account_id: UUID) -> None:
    now = time.monotonic()
    with _lock:
        bucket = _buckets[account_id]
        while bucket and now - bucket[0] > WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= MAX_CALLS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit: {MAX_CALLS} LLM calls/minute. Wait a moment.",
            )
        bucket.append(now)


def check_keyed(
    scope: str,
    key: str,
    max_calls: int,
    window_seconds: int,
    *,
    detail: str = "Too many requests. Please try again later.",
) -> None:
    """Per-key sliding-window rate limit. `scope` namespaces the buckets so
    e.g. ("auth_email", "alice@x.com") and ("auth_ip", "1.2.3.4") don't
    collide. Raises HTTPException 429 on cap. Failing silently is not an
    option for auth — burn the bucket cleanly."""
    now = time.monotonic()
    bucket_key = (scope, key)
    with _lock:
        bucket = _keyed_buckets[bucket_key]
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= max_calls:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=detail,
            )
        bucket.append(now)


# CF-Connecting-IP is only trustworthy when the app is ACTUALLY behind
# Cloudflare (CF strips + re-sets the header at the edge). In any other
# deployment path (local dev, future direct-Fly deploy, staging without
# the WAF) an attacker can pass this header themselves and pin the rate-
# limit bucket to an arbitrary value, defeating the per-IP cap. Default
# `false`; production deployment sets `TRUST_CF_CONNECTING_IP=true` in
# .env after confirming the CF proxy is enforced.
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
    peer (which is nginx / Cloudflare in production, not the user's IP)."""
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
