"""Unit tests for the Postgres-backed shared rate limiter (A5, cloud migration).

The limiter counts in the `rate_limit_counters` table via an atomic upsert
(`ON CONFLICT … DO UPDATE … RETURNING`), which runs on SQLite too — so these
run in the default lane against the in-memory test DB, no real Postgres needed.
A companion `tests/integration/test_rate_limit_pg.py` locks the same behaviour
on real Postgres (the actual target, with real cross-connection concurrency).

What's pinned here:
1. a cap admits exactly `max_calls` per window, then 429s;
2. the counter is shared (two calls hit the same row) — the "holds across
   processes" property, since every process goes through this one table;
3. scopes/keys don't collide;
4. a new window resets the count.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.db import SessionLocal, engine
from app.models.rate_limit import RateLimitCounter
from app.services import rate_limit as rl


@pytest.fixture
def rl_table():
    """Create the counter table on the in-memory test engine and clear it
    around each test (SingletonThreadPool → one shared connection, so the
    limiter's own SessionLocal() sees the same rows)."""
    RateLimitCounter.__table__.create(bind=engine, checkfirst=True)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM rate_limit_counters"))
    yield
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM rate_limit_counters"))


def test_check_admits_max_calls_then_429(rl_table) -> None:
    aid = uuid4()
    for _ in range(rl.MAX_CALLS):
        rl.check(aid)  # exactly MAX_CALLS allowed
    with pytest.raises(Exception) as exc:
        rl.check(aid)
    assert getattr(exc.value, "status_code", None) == 429


def test_counter_is_shared_across_calls(rl_table) -> None:
    """Two independent calls (standing in for two processes) increment the
    same row — this is the whole point of the DB move."""
    aid = uuid4()
    rl.check(aid)
    rl.check(aid)
    with SessionLocal() as s:
        rows = s.query(RateLimitCounter).all()
        assert len(rows) == 1
        assert rows[0].count == 2
        assert rows[0].scope == "llm_calls"
        assert rows[0].key == str(aid)


def test_check_keyed_admits_max_then_429(rl_table) -> None:
    for _ in range(5):
        rl.check_keyed("auth_email", "spam@x.test", max_calls=5, window_seconds=3600)
    with pytest.raises(Exception) as exc:
        rl.check_keyed(
            "auth_email", "spam@x.test", max_calls=5, window_seconds=3600,
            detail="nope",
        )
    assert getattr(exc.value, "status_code", None) == 429
    assert exc.value.detail == "nope"


def test_distinct_scopes_and_keys_do_not_collide(rl_table) -> None:
    rl.check_keyed("auth_email", "a@x.test", max_calls=1, window_seconds=3600)
    # Same key, different scope: independent bucket, still allowed.
    rl.check_keyed("auth_ip", "a@x.test", max_calls=1, window_seconds=3600)
    # Same scope, different key: independent bucket, still allowed.
    rl.check_keyed("auth_email", "b@x.test", max_calls=1, window_seconds=3600)
    # The first bucket is now at cap → 429.
    with pytest.raises(Exception) as exc:
        rl.check_keyed("auth_email", "a@x.test", max_calls=1, window_seconds=3600)
    assert getattr(exc.value, "status_code", None) == 429


def test_new_window_resets_the_count(rl_table, monkeypatch) -> None:
    aid = uuid4()
    base = 1_000_000  # arbitrary fixed epoch, aligned to a window start
    monkeypatch.setattr(rl, "_now", lambda: base)
    for _ in range(rl.MAX_CALLS):
        rl.check(aid)
    with pytest.raises(HTTPException):
        rl.check(aid)
    # Jump a full window forward → fresh bucket, allowed again.
    monkeypatch.setattr(rl, "_now", lambda: base + rl.WINDOW_SECONDS)
    rl.check(aid)


def test_sweep_expired_drops_old_windows_only(rl_table, monkeypatch) -> None:
    aid = uuid4()
    monkeypatch.setattr(rl, "_now", lambda: 1_000_000)
    rl.check(aid)  # old-window row
    monkeypatch.setattr(rl, "_now", lambda: 1_000_000 + 10_000)
    rl.check(aid)  # current-window row
    live_now = 1_000_000 + 10_000
    live_window_start = live_now - (live_now % rl.WINDOW_SECONDS)
    with SessionLocal() as s:
        deleted = rl.sweep_expired(s, older_than_seconds=3600)
        s.commit()
        assert deleted == 1
        remaining = s.query(RateLimitCounter).all()
        assert len(remaining) == 1
        assert remaining[0].window_start == live_window_start
