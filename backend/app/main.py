import logging
import os
import re
import sys
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.accounts import router as accounts_router
from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.background import router as background_router
from app.api.career_base import router as career_base_router
from app.api.coach import router as coach_router
from app.api.feedback import router as feedback_router
from app.api.funnel import router as funnel_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.leads import router as leads_router
from app.api.mock_interview import router as mock_interview_router
from app.api.personality import router as personality_router
from app.api.strategy import router as strategy_router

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

# ── Sentry (optional — install sentry-sdk[fastapi] to enable) ─────────────────
_SENTRY_DSN = os.environ.get("SENTRY_DSN", "")

# Query parameters that must never reach Sentry. `token` is the magic-link
# token — already captured by nginx access logs, browser history, etc., but
# Sentry is the one place we can scrub. Pre-launch security audit P0 #9.
_SENSITIVE_QUERY_PARAMS = re.compile(
    r"(?i)(token|api_key|password|secret|authorization)=[^&]*"
)


def _scrub_url(url: str) -> str:
    """Replace the VALUES of sensitive query parameters with [REDACTED].
    Operates on the URL string so it works regardless of how Sentry
    represents the request (str vs split dict)."""
    return _SENSITIVE_QUERY_PARAMS.sub(lambda m: m.group(0).split("=", 1)[0] + "=[REDACTED]", url)


def _sentry_before_send(event: dict, _hint: dict) -> dict | None:
    """Strip magic-link tokens (and other obviously-sensitive query params)
    from anything Sentry would persist. Scrubs both the top-level request
    URL and the breadcrumbs that captured pre-error HTTP transitions.

    Fails CLOSED on scrub error — returns None to drop the event entirely.
    A scrub-hook bug or a future Sentry SDK shape change would otherwise
    silently re-open the exact token-leak vulnerability this hook was
    written to close. Dropping the event is a recoverable loss (the error
    is also in application logs via log.warning); a leaked magic-link
    token in Sentry is not."""
    try:
        req = event.get("request") or {}
        if isinstance(req.get("url"), str):
            req["url"] = _scrub_url(req["url"])
        if isinstance(req.get("query_string"), str):
            req["query_string"] = _SENSITIVE_QUERY_PARAMS.sub(
                lambda m: m.group(0).split("=", 1)[0] + "=[REDACTED]", req["query_string"]
            )
        for crumb in event.get("breadcrumbs", {}).get("values", []) or []:
            data = crumb.get("data") or {}
            if isinstance(data.get("url"), str):
                data["url"] = _scrub_url(data["url"])
    except Exception:  # pragma: no cover
        log.warning("Sentry before_send scrub failed (event dropped)", exc_info=True)
        return None
    return event


if _SENTRY_DSN:
    try:
        import sentry_sdk
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
        sentry_sdk.init(
            dsn=_SENTRY_DSN,
            integrations=[FastApiIntegration(), SqlalchemyIntegration()],
            traces_sample_rate=0.1,
            send_default_pii=False,
            before_send=_sentry_before_send,
        )
        log.info("Sentry initialised")
    except ImportError:
        log.warning("SENTRY_DSN set but sentry-sdk not installed — skipping")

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
    yield
    # No startup/shutdown work today. Add here if/when needed.


app = FastAPI(title="Clarumen API", version="0.1.0", lifespan=lifespan)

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
app.include_router(admin_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(background_router, prefix="/api")
app.include_router(career_base_router, prefix="/api")
app.include_router(coach_router, prefix="/api")
app.include_router(feedback_router, prefix="/api")
app.include_router(funnel_router, prefix="/api")
app.include_router(health_router, prefix="/api")
app.include_router(personality_router, prefix="/api")
app.include_router(strategy_router, prefix="/api")
app.include_router(jobs_router, prefix="/api")
app.include_router(leads_router, prefix="/api")
app.include_router(mock_interview_router, prefix="/api")


@app.get("/")
def root() -> dict:
    return {"name": "clarumen", "status": "ok"}
