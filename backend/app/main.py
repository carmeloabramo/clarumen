from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin import router as admin_router
from app.api.career_base import router as career_base_router
from app.api.coach import router as coach_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.personality import router as personality_router
from app.api.profiles import router as profiles_router
from app.api.strategy import router as strategy_router

app = FastAPI(title="Job Applier API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:8080"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(admin_router, prefix="/api")
app.include_router(career_base_router, prefix="/api")
app.include_router(coach_router, prefix="/api")
app.include_router(health_router, prefix="/api")
app.include_router(personality_router, prefix="/api")
app.include_router(profiles_router, prefix="/api")
app.include_router(strategy_router, prefix="/api")
app.include_router(jobs_router, prefix="/api")


@app.get("/")
def root() -> dict:
    return {"name": "job-applier", "status": "ok"}
