"""Liveness, readiness and version probes.

The first two are deliberately separate — see the comment on `readiness` for
why merging them would be actively harmful.
"""

import os
import threading
import time

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db

router = APIRouter()


@router.get("/health")
def health() -> dict:
    # Liveness only: no DB round-trip. This endpoint is unauthenticated and
    # reachable through the edge, so it must not be a free way to make the
    # box hit Postgres on every request. Deep DB/queue/LLM checks live behind
    # the admin-gated /admin/health, which does its own ping.
    #
    # It is ALSO Render's `healthCheckPath` (render.yaml). Do not add a DB
    # check here — see `readiness` below for what that would cost.
    return {"status": "ok"}


# ── Readiness (Bucket A A14 follow-up, 2026-08-21) ───────────────────────────
# `/health` above answers 200 with Postgres down — correct for liveness, useless
# for an uptime monitor, which is why a DB outage had no alerting at all. This
# endpoint closes that gap without touching the liveness path.
#
# Why not just add `SELECT 1` to `/health`? Render's health-check docs: 15s of
# consecutive failures stops traffic to the instance, 60s RESTARTS it and fires
# an "unhealthy service" notification. Restarting the API does not fix Postgres,
# so a DB outage would become a DB outage + an API restart loop + a stream of
# alerts blaming the wrong component. Liveness must stay dumb.
_READY_TTL_SECONDS = 10.0
# Hard ceiling on how old a cached answer may be before we stop vouching for it.
# The TTL alone is NOT enough. If `_probe_db` *hangs* rather than raising — a
# black-holed DB host, a connection with no timeout — the thread holding
# `_ready_lock` never releases it, every later request falls to the
# lock-contended branch, and "serve the last known answer" quietly becomes
# "serve last week's answer" with a 200. The documented Kuma monitor checks the
# status code only, so that would be invisible: one request times out (reported
# down), the 30s retry gets an instant cached "ok", and a total outage reads as
# a blip. Beyond this ceiling we answer 503 instead. 6x the TTL, comfortably
# longer than a healthy probe and far shorter than an outage anyone would care
# about missing.
_READY_MAX_STALE_SECONDS = 60.0
_ready_lock = threading.Lock()
# (db_ok, checked_at_monotonic). None until the first probe completes.
_ready_cache: tuple[bool, float] | None = None


def _reset_ready_cache() -> None:
    """Clear the memoised probe result. Test seam — nothing in app code calls this."""
    global _ready_cache
    with _ready_lock:
        _ready_cache = None


def _probe_db(db: Session) -> bool:
    try:
        db.execute(text("SELECT 1"))
        return True
    except Exception:
        # Any driver/connection/timeout error means "not ready". Deliberately
        # broad: the caller only needs up-or-down, and an unexpected exception
        # class escaping here would 500 the probe an operator relies on.
        return False


@router.get("/health/ready")
def readiness(response: Response, db: Session = Depends(get_db)) -> dict:
    """Readiness: is the API able to serve, i.e. can it reach Postgres?

    200 `{"status":"ok","db":"ok"}` / 503 `{"status":"degraded","db":"down"}`.
    Point external uptime monitors here, NOT at `/health` — see docs/07-deployment.md.

    The result is memoised for `_READY_TTL_SECONDS`, and the cache is the entire
    abuse defence: at a 60s monitor interval every check is a fresh probe, while
    a flood of requests still costs Postgres at most one `SELECT 1` per TTL per
    process. That bound is what makes it safe to expose a DB-touching endpoint
    where `/health` could not be.

    Deliberately NOT rate-limited via `services/rate_limit.py`: that limiter is
    Postgres-backed (`rate_limit_counters`, migration 0191), so it would hit the
    database in order to decide whether to check the database — failing exactly
    when this endpoint matters most.

    Single-flight via a NON-BLOCKING lock acquire. FastAPI runs `def` endpoints
    in a threadpool, so a blocking lock held across a *hung* (rather than
    refused) connection would pile threads up and starve the pool — a
    self-inflicted outage in the endpoint meant to detect outages. If another
    thread is already probing we serve the previous answer instead of waiting.
    """
    global _ready_cache

    now = time.monotonic()
    cached = _ready_cache
    if cached is not None and (now - cached[1]) < _READY_TTL_SECONDS:
        return _ready_payload(response, db_ok=cached[0], age_s=int(now - cached[1]))

    if _ready_lock.acquire(blocking=False):
        try:
            db_ok = _probe_db(db)
            _ready_cache = (db_ok, time.monotonic())
        finally:
            _ready_lock.release()
        return _ready_payload(response, db_ok=db_ok, age_s=0)

    # Another thread holds the probe. Serve the last known answer rather than
    # queueing behind it. `cached` is deliberately the snapshot taken before the
    # acquire attempt and is not re-read: the whole point of this branch is to
    # answer without waiting on whatever the other thread is doing.
    if cached is not None:
        age = now - cached[1]
        if age < _READY_MAX_STALE_SECONDS:
            return _ready_payload(response, db_ok=cached[0], age_s=int(age))
        # The probe has been stuck longer than we are willing to vouch for.
        # Report not-ready rather than keep echoing a stale success — see
        # `_READY_MAX_STALE_SECONDS`.
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "stale", "db": "unknown", "age_s": int(age)}

    # Cold start with concurrent first requests — no answer to give yet. 503 so
    # a monitor treats "don't know" as not-ready, which is the safe direction.
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "unknown", "db": "unknown"}


def _ready_payload(response: Response, *, db_ok: bool, age_s: int) -> dict:
    """Shape the response and set the status code. `age_s` is how stale the
    underlying probe is, so an operator reading a 503 can tell a fresh failure
    from a cached one."""
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "degraded", "db": "down", "age_s": age_s}
    return {"status": "ok", "db": "ok", "age_s": age_s}


# ── Version (2026-08-21) ─────────────────────────────────────────────────────
# "Did my commit actually ship?" had no answer from outside the platform.
# `main.py` sets a hardcoded `version="0.1.0"` that has never moved, so the
# running image was indistinguishable from any other over HTTP.
#
# The gap that matters is not "did the deploy break something" — `/health/ready`
# covers that — but "did the deploy happen at all". A FAILED Render build is
# invisible externally: Render keeps serving the previous image, so the app looks
# perfectly healthy while the commit never shipped. Those two states were
# indistinguishable without reaching for the Render API.
#
# `branch` is in the payload for a specific reason. On 2026-08-20/21 every
# `render.yaml` edit was silently inert for a day because the Blueprint still
# tracked `feat/cloud-migration`; the services deployed from `main` independently
# so nothing looked wrong (docs/07-deployment.md). A deploy reporting the branch
# it came from makes that class of mistake visible instead of archaeological.
#
# PUBLIC, matching `/health`. The repo is private, so a commit SHA identifies
# nothing an outsider can resolve, and gating this behind auth would defeat the
# point — the value is checking a deploy from anywhere, including an uptime
# monitor with no credentials. Revisit if the repo is ever made public: a SHA
# would then pin the exact source of a running instance.
#
# Env-only, deliberately. No git shell-out — the container has no `.git`, and an
# endpoint that spawns a subprocess is a worse idea than one that reads three
# environment variables.
@router.get("/version")
def version() -> dict:
    """Which build is serving this request.

    `{"commit": "<12 hex>", "branch": "main", "service": "clarumen-api"}`.

    Read per-request rather than memoised at import: these are fixed for the
    life of the process, so caching buys nothing, and reading live keeps the
    endpoint honest and trivially testable.

    Every field falls back to `"unknown"` rather than being omitted — locally
    and in tests none of these are set, and a stable key set is easier to
    assert on and to alert on than one that changes shape by environment.
    """
    return {
        # Short SHA. Full 40 chars adds nothing a human wants to read, and
        # 12 is unambiguous well past any plausible repo size.
        "commit": (os.environ.get("RENDER_GIT_COMMIT") or "unknown")[:12],
        "branch": os.environ.get("RENDER_GIT_BRANCH") or "unknown",
        "service": os.environ.get("RENDER_SERVICE_NAME") or "unknown",
    }
