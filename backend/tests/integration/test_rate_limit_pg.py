"""Real-Postgres integration tests for the shared rate limiter (A5).

The SQLite unit tests (tests/services/test_rate_limit.py) cover the behaviour;
these lock the same contract on real Postgres — the actual target — where the
atomic upsert must serialise real concurrent connections, not one shared SQLite
connection. CI-only (marker `pg_integration`); assumes migrations applied
(head ≥ 0191, which creates rate_limit_counters).

The limiter commits on its OWN SessionLocal(), so its rows survive the `db`
fixture's rollback — each test uses a unique key and deletes its rows explicitly.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import SessionLocal
from app.models.rate_limit import RateLimitCounter
from app.services import rate_limit as rl

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def _cleanup(db, scope: str, key: str) -> None:
    db.execute(
        text("DELETE FROM rate_limit_counters WHERE scope = :s AND key = :k"),
        {"s": scope, "k": key},
    )
    db.commit()


def test_upsert_shares_one_row_across_sessions(db) -> None:
    key = uuid4().hex
    try:
        rl.check_keyed("it_test", key, max_calls=5, window_seconds=3600)
        rl.check_keyed("it_test", key, max_calls=5, window_seconds=3600)
        rows = (
            db.query(RateLimitCounter)
            .filter(RateLimitCounter.scope == "it_test", RateLimitCounter.key == key)
            .all()
        )
        assert len(rows) == 1
        assert rows[0].count == 2  # two separate SessionLocal()s hit the same row
    finally:
        _cleanup(db, "it_test", key)


def test_cap_holds_then_429(db) -> None:
    key = uuid4().hex
    try:
        for _ in range(3):
            rl.check_keyed("it_test", key, max_calls=3, window_seconds=3600)
        with pytest.raises(Exception) as exc:
            rl.check_keyed("it_test", key, max_calls=3, window_seconds=3600)
        assert getattr(exc.value, "status_code", None) == 429
    finally:
        _cleanup(db, "it_test", key)


def test_sweep_expired_deletes_only_dead_windows(db) -> None:
    scope, key = "it_test_sweep", uuid4().hex
    try:
        # One row far in the past (dead), one now (live).
        old = 1_000_000
        db.execute(
            text(
                "INSERT INTO rate_limit_counters (scope, key, window_start, count) "
                "VALUES (:s, :k, :w, 1)"
            ),
            {"s": scope, "k": key, "w": old},
        )
        db.commit()
        rl.check_keyed(scope, key, max_calls=99, window_seconds=60)  # live row, now
        deleted = rl.sweep_expired(db, older_than_seconds=3600)
        db.commit()
        assert deleted >= 1
        remaining = (
            db.query(RateLimitCounter)
            .filter(RateLimitCounter.scope == scope, RateLimitCounter.key == key)
            .all()
        )
        assert all(r.window_start != old for r in remaining)
        assert len(remaining) == 1  # only the live window survives
    finally:
        _cleanup(db, scope, key)
