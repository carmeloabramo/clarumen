import logging
import os
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin import router as admin_router
from app.api.auth import router as auth_router
from app.api.career_base import router as career_base_router
from app.api.coach import router as coach_router
from app.api.feedback import router as feedback_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.personality import router as personality_router
from app.api.profiles import router as profiles_router
from app.api.strategy import router as strategy_router

log = logging.getLogger(__name__)

# ── Sentry (optional — install sentry-sdk[fastapi] to enable) ─────────────────
_SENTRY_DSN = os.environ.get("SENTRY_DSN", "")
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
        )
        log.info("Sentry initialised")
    except ImportError:
        log.warning("SENTRY_DSN set but sentry-sdk not installed — skipping")

# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(title="Clarumen API", version="0.1.0")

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


app.include_router(admin_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(career_base_router, prefix="/api")
app.include_router(coach_router, prefix="/api")
app.include_router(feedback_router, prefix="/api")
app.include_router(health_router, prefix="/api")
app.include_router(personality_router, prefix="/api")
app.include_router(profiles_router, prefix="/api")
app.include_router(strategy_router, prefix="/api")
app.include_router(jobs_router, prefix="/api")


@app.get("/")
def root() -> dict:
    return {"name": "clarumen", "status": "ok"}
