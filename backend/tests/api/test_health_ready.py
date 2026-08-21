"""Liveness / readiness split (`app/api/health.py`).

Unlike most `tests/api/*` files — which are AST guards to avoid booting the app —
these use a live `TestClient` with `get_db` overridden by a fake session. No real
database is involved: the whole point is to exercise the *failure* branch, which a
working Postgres cannot produce on demand.

The invariant these exist to protect is subtle and easy to undo. `/api/health` is
Render's `healthCheckPath`, and Render restarts an instance after 60s of
consecutive failures. If someone "improves" liveness by adding a DB check, a
Postgres outage starts restarting the API — a DB outage plus an API restart loop,
with alerts blaming the wrong component. `test_liveness_does_not_touch_the_db` and
`test_render_healthcheck_still_points_at_liveness` are the two guards on that.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app.api import health as health_mod
from app.db import get_db
from app.main import app

_REPO_ROOT = Path(__file__).resolve().parents[3]


class _FakeSession:
    """Minimal stand-in for a SQLAlchemy Session. Counts `execute` calls so a
    test can assert the TTL cache actually suppressed a probe."""

    def __init__(self, *, raises: bool = False) -> None:
        self.raises = raises
        self.execute_calls = 0

    def execute(self, *_args, **_kwargs):
        self.execute_calls += 1
        if self.raises:
            raise RuntimeError("connection refused")
        return None


@pytest.fixture(autouse=True)
def _clear_cache():
    """The probe cache is module-level, so it leaks between tests. Clear on both
    sides: a stale entry would make an assertion pass for the wrong reason."""
    health_mod._reset_ready_cache()
    yield
    health_mod._reset_ready_cache()
    app.dependency_overrides.pop(get_db, None)


def _client_with(session: _FakeSession) -> TestClient:
    app.dependency_overrides[get_db] = lambda: session
    return TestClient(app)


def test_liveness_does_not_touch_the_db():
    """`/api/health` must answer 200 even with Postgres unreachable.

    This is not a quirk being preserved — it is what stops Render restarting the
    API during a database outage. See the module docstring.
    """
    session = _FakeSession(raises=True)
    resp = _client_with(session).get("/api/health")

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert session.execute_calls == 0, "liveness must not query the database"


def test_readiness_ok_when_db_reachable():
    session = _FakeSession()
    resp = _client_with(session).get("/api/health/ready")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert session.execute_calls == 1


def test_readiness_503_when_db_down():
    session = _FakeSession(raises=True)
    resp = _client_with(session).get("/api/health/ready")

    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["db"] == "down"


def test_readiness_caches_within_ttl():
    """Two requests inside the TTL cost one probe.

    This bound is the endpoint's only abuse defence — it is what makes a
    DB-touching, unauthenticated, edge-reachable route safe to expose.
    """
    session = _FakeSession()
    client = _client_with(session)

    first = client.get("/api/health/ready")
    second = client.get("/api/health/ready")

    assert first.status_code == second.status_code == 200
    assert session.execute_calls == 1, "second request should have been served from cache"


def test_readiness_reprobes_after_ttl(monkeypatch):
    """A zero TTL makes every request re-probe — the cache must expire, or a
    database that recovered (or died) would never be noticed."""
    monkeypatch.setattr(health_mod, "_READY_TTL_SECONDS", 0.0)
    session = _FakeSession()
    client = _client_with(session)

    client.get("/api/health/ready")
    client.get("/api/health/ready")

    assert session.execute_calls == 2


def test_readiness_reflects_recovery(monkeypatch):
    """Down → up transitions must surface once the cache expires; a monitor that
    latches on the first failure is worse than none."""
    monkeypatch.setattr(health_mod, "_READY_TTL_SECONDS", 0.0)
    session = _FakeSession(raises=True)
    client = _client_with(session)

    assert client.get("/api/health/ready").status_code == 503
    session.raises = False
    assert client.get("/api/health/ready").status_code == 200


def test_render_healthcheck_still_points_at_liveness():
    """`healthCheckPath` must stay on `/api/health`.

    Pointing Render at `/api/health/ready` would arm exactly the behaviour the
    readiness split was built to avoid: Render restarting API instances every
    time Postgres has a bad minute.
    """
    blueprint = yaml.safe_load((_REPO_ROOT / "render.yaml").read_text())
    web = [s for s in blueprint["services"] if s["type"] == "web"]

    assert web, "render.yaml has no web service"
    for service in web:
        assert service.get("healthCheckPath") == "/api/health", (
            f"{service['name']} healthCheckPath must be the liveness path, "
            f"not {service.get('healthCheckPath')!r}"
        )


# ── Lock-contention paths (added after code review, 2026-08-21) ───────────────
# The sequential tests above never exercise these branches: `_FakeSession.execute`
# is instant, so the lock is never contended. But the contended path is where the
# novel logic lives, and where the staleness bug was found — a hung probe holds
# `_ready_lock` forever, and without a ceiling every later request echoes the last
# good answer with a 200. Holding the lock directly makes that deterministic; no
# sleeps, no flakes.


@contextmanager
def _probe_lock_held():
    """Simulate a probe thread that is stuck (hung DB, no timeout to save it)."""
    health_mod._ready_lock.acquire()
    try:
        yield
    finally:
        health_mod._ready_lock.release()


def test_readiness_serves_cache_while_a_probe_is_in_flight():
    """Contended + cache recent → serve it rather than queue behind the probe.

    Queueing is what would starve the threadpool, so this branch is deliberate.
    """
    health_mod._ready_cache = (True, time.monotonic() - 15)  # stale vs TTL, well inside ceiling
    with _probe_lock_held():
        resp = TestClient(app).get("/api/health/ready")

    assert resp.status_code == 200
    assert resp.json()["db"] == "ok"
    assert resp.json()["age_s"] >= 15


def test_readiness_stops_trusting_a_cache_older_than_the_ceiling():
    """The regression this was written for: a hung probe must not produce an
    indefinite 200. Past `_READY_MAX_STALE_SECONDS` the answer becomes 503.

    Without the ceiling this returns `200 {"db":"ok"}` forever, and the
    status-code-only Kuma monitor reports a total outage as green.
    """
    age = health_mod._READY_MAX_STALE_SECONDS + 30
    health_mod._ready_cache = (True, time.monotonic() - age)
    with _probe_lock_held():
        resp = TestClient(app).get("/api/health/ready")

    assert resp.status_code == 503, "a stuck probe must not keep serving a stale success"
    body = resp.json()
    assert body["status"] == "stale"
    assert body["db"] == "unknown"
    assert body["age_s"] >= health_mod._READY_MAX_STALE_SECONDS


def test_readiness_cold_start_under_contention_reports_unknown():
    """Contended with no cache at all — the only path that can answer nothing.
    503 so a monitor treats "don't know" as not-ready, the safe direction."""
    health_mod._ready_cache = None
    with _probe_lock_held():
        resp = TestClient(app).get("/api/health/ready")

    assert resp.status_code == 503
    assert resp.json() == {"status": "unknown", "db": "unknown"}


def test_probe_is_single_flight_under_real_concurrency():
    """Only one thread may probe at a time; the others answer from cache.

    Uses a probe that blocks on an event so the overlap is real rather than
    simulated, and asserts the DB saw exactly one query for N concurrent requests
    — the property that makes this endpoint safe to expose.
    """
    health_mod._ready_cache = (True, time.monotonic() - 15)  # forces the non-fresh path
    release = threading.Event()
    calls = []

    class _BlockingSession:
        def execute(self, *_a, **_kw):
            calls.append(1)
            release.wait(timeout=5)
            return None

    app.dependency_overrides[get_db] = lambda: _BlockingSession()
    client = TestClient(app)
    results: list[int] = []

    def _hit():
        results.append(client.get("/api/health/ready").status_code)

    threads = [threading.Thread(target=_hit) for _ in range(6)]
    for t in threads:
        t.start()
    # Let the winner enter the probe and the rest fall through to the cache.
    time.sleep(0.3)
    release.set()
    for t in threads:
        t.join(timeout=10)

    assert len(calls) == 1, f"probe must be single-flight, saw {len(calls)} queries"
    assert results == [200] * 6
