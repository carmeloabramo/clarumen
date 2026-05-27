import logging
import os
import re
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.accounts import router as accounts_router
from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.career_base import router as career_base_router
from app.api.coach import router as coach_router
from app.api.feedback import router as feedback_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.mock_interview import router as mock_interview_router
from app.api.personality import router as personality_router
from app.api.strategy import router as strategy_router

log = logging.getLogger(__name__)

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

    Startup: re-queue assessments stuck in 'running' state from a prior
    process death. Migration 0060 + assessment_runner.fire_assessment
    uses FastAPI BackgroundTasks for auto-fire; if the worker was
    killed mid-LLM-call, the row stays at 'running' forever without
    this sweep.
    """
    try:
        from app.services.assessment_runner import sweep_orphans

        sweep_orphans()
    except Exception:
        # Don't crash the app on a startup-hook failure. The sweep is
        # a self-healing nicety, not a correctness requirement.
        log.warning("Startup orphan sweep failed (non-critical)", exc_info=True)
    yield
    # No shutdown work today. Add here if/when needed.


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
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    rid = request.headers.get("X-Request-ID") or str(uuid.uuid4())[:8]
    request.state.request_id = rid
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    return response


app.include_router(accounts_router, prefix="/api")
app.include_router(admin_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(career_base_router, prefix="/api")
app.include_router(coach_router, prefix="/api")
app.include_router(feedback_router, prefix="/api")
app.include_router(health_router, prefix="/api")
app.include_router(personality_router, prefix="/api")
app.include_router(strategy_router, prefix="/api")
app.include_router(jobs_router, prefix="/api")
app.include_router(mock_interview_router, prefix="/api")


@app.get("/")
def root() -> dict:
    return {"name": "clarumen", "status": "ok"}
