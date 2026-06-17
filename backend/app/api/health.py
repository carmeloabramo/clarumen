from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health() -> dict:
    # Liveness only: no DB round-trip. This endpoint is unauthenticated and
    # reachable through the edge, so it must not be a free way to make the
    # box hit Postgres on every request. Deep DB/queue/LLM checks live behind
    # the admin-gated /admin/health, which does its own ping.
    return {"status": "ok"}
