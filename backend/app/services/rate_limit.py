"""In-memory per-profile rate limiter (10 LLM calls/min)."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock
from uuid import UUID

from fastapi import HTTPException, status

WINDOW_SECONDS = 60
MAX_CALLS = 10

_buckets: dict[UUID, deque[float]] = defaultdict(deque)
_lock = Lock()


def check(profile_id: UUID) -> None:
    now = time.monotonic()
    with _lock:
        bucket = _buckets[profile_id]
        while bucket and now - bucket[0] > WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= MAX_CALLS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit: {MAX_CALLS} LLM calls/minute. Wait a moment.",
            )
        bucket.append(now)
