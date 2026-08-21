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
