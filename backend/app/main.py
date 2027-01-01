# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Carmelo Abramo. Additional terms apply: see NOTICE.md.
import logging
import os
import sys
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.routing import Route

from app.api.accounts import router as accounts_router
from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.auth_local import router as auth_local_router
from app.api.background import router as background_router
from app.api.billing import router as billing_router
from app.api.capture import router as capture_router
from app.api.career_base import router as career_base_router
from app.api.coach import router as coach_router
from app.api.connected_apps import router as connected_apps_router
from app.api.demo import admin_router as demo_admin_router
from app.api.demo import router as demo_router
from app.api.feedback import router as feedback_router
from app.api.funnel import router as funnel_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.leads import router as leads_router
from app.api.mock_interview import router as mock_interview_router
from app.api.model_lab import router as model_lab_router
from app.api.oauth import public_router as oauth_public_router
from app.api.oauth import router as oauth_router
from app.api.personality import router as personality_router
from app.api.practice import actions_router as practice_actions_router
from app.api.practice import client_router as practice_client_router
from app.api.practice import router as practice_router
from app.api.profile import router as profile_router
from app.api.strategy import router as strategy_router
from app.mcp_server import mcp_endpoint, run_session_manager
from app.observability import init_sentry

# ── Structured logging (Bucket A A13) ─────────────────────────────────────────
# structlog feeds JSON to stdout for Loki / Grafana consumption later.
# Existing `logging.getLogger(__name__)` calls across the codebase automatically
# render through the structlog pipeline via the stdlib bridge — no per-module
# rewrites needed. Request-scoped contextvars (`request_id`, `account_id`) are
# bound in the middleware below and appear on every log line emitted during
# the request.
#
# Output format:
#   - JSON when `LOG_FORMAT=json` (production, NAS, CI)
#   - Pretty key=value when unset (local dev, easier to read)


def _configure_structlog() -> None:
    json_mode = os.environ.get("LOG_FORMAT", "").lower() == "json"
    timestamper = structlog.processors.TimeStamper(fmt="iso", utc=True)
    shared_processors: list = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        timestamper,
    ]
    if json_mode:
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=False)
    # stdlib bridge: every `logging.getLogger(...)` call produces structlog output
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    )
    # fontTools' subsetter reports every glyph decision at INFO — ~250 lines per
    # PDF render, ~1,250 per tailoring flow, which buried the signal during the
    # 2026-08-24 latency investigation. Its child loggers set no level of their
    # own, so raising the parent is enough. API-process only, because `render_cv`
    # is called only from `api/jobs.py`: if rendering ever moves to the worker,
    # this moves to a shared helper in `observability.py` rather than being
    # copied (see the one-copy rationale on `init_sentry`).
    logging.getLogger("fontTools").setLevel(logging.WARNING)
    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )
    root = logging.getLogger()
    for handler in root.handlers:
        handler.setFormatter(formatter)


_configure_structlog()
log = structlog.get_logger(__name__)

# ── Sentry ────────────────────────────────────────────────────────────────────
# Init + the token-scrubbing before_send hook live in `app/observability.py`, so
# the worker and cron entrypoints share one copy of the security-critical scrub
# rather than three that can drift. No-ops when SENTRY_DSN is unset.
if init_sentry("api", fastapi=True):
    log.info("Sentry initialised")

# ── App ───────────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Lifespan replaces the deprecated @app.on_event("startup") /
    "shutdown" decorators. Startup work runs before the first request;
    shutdown work runs after the last response.

    The old startup orphan sweep is gone (Stage 0 throughput design,
    2026-06-06): assessment recovery is now continuous — the worker's
    reaper re-queues expired leases (services/assessment_queue.py) —
    instead of depending on this API process restarting.
    """
    # The MCP endpoint's session manager owns a task group for the life of
    # the process (app/mcp_server.py). Stateless, so nothing to drain.
    async with run_session_manager():
        yield


# The interactive docs and the OpenAPI schema publish the full route map —
# every admin endpoint included — to anyone who asks. Useful locally, a free
# reconnaissance aid in production, so they are off whenever the process runs
# on Render (`RENDER_SERVICE_NAME` is the same discriminator observability.py
# uses for "production").
_ON_RENDER = bool(os.environ.get("RENDER_SERVICE_NAME"))

app = FastAPI(
    title="Clarumen API",
    version="0.1.0",  # x-release-please-version
    lifespan=lifespan,
    docs_url=None if _ON_RENDER else "/docs",
    redoc_url=None if _ON_RENDER else "/redoc",
    openapi_url=None if _ON_RENDER else "/openapi.json",
)

_ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "CORS_ORIGINS", "http://localhost:5173,http://localhost:8080"
    ).split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_ALLOWED_ORIGINS,
    allow_credentials=True,
    # Explicit lists instead of "*" — defence-in-depth (Bucket B B5).
    # Methods set = union actually used across `app/api/*.py` routers
    # (43 GET, 41 POST, 10 PUT, 8 PATCH, 8 DELETE). OPTIONS is the
    # CORS preflight verb.
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    # Content-Type is the only header the frontend sends today
    # (frontend/src/api.ts). X-Request-ID is accepted so a client can
    # optionally seed request correlation; main.py:198 reads it on the
    # way in if present.
    allow_headers=["Content-Type", "X-Request-ID"],
    # The backend has been setting `X-Request-ID` on every response
    # since PR 4 but browsers strip it from JS reach unless exposed.
    # Frontend can now surface the id in support-handoff toasts.
    expose_headers=["X-Request-ID"],
    max_age=600,
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Baseline security headers on every API response (P1-7).

    The API (api.clarumen.com on Render) serves JSON plus inline PDFs with
    PII (jobs.py). The app owns these headers directly — nginx is retired in
    the cloud target and Cloudflare is a pass-through edge — so set them here.
    `setdefault` so an edge- or endpoint-set header still wins.

    - HSTS: no-op over plain HTTP (browsers ignore it), so safe for LAN
      dev; protects the Cloudflare-fronted production origin.
    - CSP `default-src 'none'`: API responses are data, not documents —
      nothing should execute. `frame-ancestors 'none'` + X-Frame-Options
      DENY block ALL framing, including same-origin. The one endpoint
      with a same-origin iframe preview (jobs.py serve_cv_pdf) opts out
      to SAMEORIGIN / 'self' by setting its own headers — setdefault
      below makes endpoint-set headers win, same as edge-set ones.
    - nosniff: a JSON/PDF response must never be content-sniffed into
      something executable.

    The frontend bundle is served by Cloudflare Pages (clarumen.com), a
    separate origin — its CSP is configured there, not here.
    """
    response = await call_next(request)
    h = response.headers
    h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    h.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    return response


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    """Per-request structured-logging context (Bucket A A13).

    Sets `request.state.request_id` (kept for any existing reader) AND binds
    the same id plus the resolved account_id (if any) into structlog's
    contextvars so every log line emitted during this request carries them.
    Clears the contextvars after the response to prevent cross-request leakage
    on the same worker thread.
    """
    rid = request.headers.get("X-Request-ID") or str(uuid.uuid4())[:8]
    request.state.request_id = rid
    # Best-effort session_id resolution from the signed session cookie.
    # Bucket B B4 — cookie payload is the auth_sessions row id (not
    # account_id). The account_id is recoverable from the auth_events row
    # keyed by the same request_id when operators need it; binding the
    # opaque session_id here keeps the middleware DB-roundtrip-free.
    sid = None
    try:
        from app.services.session import COOKIE_NAME, decode_session

        cookie = request.cookies.get(COOKIE_NAME)
        if cookie:
            sid = decode_session(cookie)
    except Exception:  # pragma: no cover — non-critical log binding
        pass
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        request_id=rid,
        session_id=sid,
        path=request.url.path,
        method=request.method,
    )
    try:
        response = await call_next(request)
    finally:
        structlog.contextvars.clear_contextvars()
    response.headers["X-Request-ID"] = rid
    return response


app.include_router(accounts_router, prefix="/api")
# Before admin_router so /admin/demo is matched here, not by a broader admin path.
app.include_router(demo_admin_router, prefix="/api")
app.include_router(admin_router, prefix="/api")
app.include_router(model_lab_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(auth_local_router, prefix="/api")
app.include_router(demo_router, prefix="/api")
app.include_router(background_router, prefix="/api")
app.include_router(billing_router, prefix="/api")
app.include_router(capture_router, prefix="/api")
app.include_router(career_base_router, prefix="/api")
app.include_router(coach_router, prefix="/api")
app.include_router(connected_apps_router, prefix="/api")
app.include_router(feedback_router, prefix="/api")
app.include_router(funnel_router, prefix="/api")
app.include_router(health_router, prefix="/api")
app.include_router(personality_router, prefix="/api")
app.include_router(practice_router, prefix="/api")
app.include_router(practice_client_router, prefix="/api")
app.include_router(practice_actions_router, prefix="/api")
app.include_router(strategy_router, prefix="/api")
app.include_router(jobs_router, prefix="/api")
app.include_router(leads_router, prefix="/api")
app.include_router(mock_interview_router, prefix="/api")
app.include_router(profile_router, prefix="/api")
app.include_router(oauth_router, prefix="/api")
# OAuth 2.1 for /mcp: well-known metadata and /oauth/* at the API root.
app.include_router(oauth_public_router)
# MCP server (Phase 0, dark until platform_config.mcp_enabled + per-account
# checkbox). A plain route, not a Mount, so "/mcp" never redirects to "/mcp/".
# Bearer token only; see app/mcp_server.py.
app.router.routes.append(Route("/mcp", endpoint=mcp_endpoint, methods=["GET", "POST", "DELETE"]))
# "https://api.clarumen.com/mcp." is an easy paste (the URL at the end of a
# sentence). OAuth works with it but every call would 404, so serve it too.
app.router.routes.append(Route("/mcp.", endpoint=mcp_endpoint, methods=["GET", "POST", "DELETE"]))


@app.get("/")
def root() -> dict:
    return {"name": "clarumen", "status": "ok"}
