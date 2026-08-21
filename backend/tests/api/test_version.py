"""`GET /api/version` (`app/api/health.py`).

Exists to answer "did my commit actually ship?" from outside the platform.
Before it, a *failed* Render build was indistinguishable from a successful one
over HTTP — Render keeps serving the previous image, so the app stays healthy
while the commit never lands. `/health/ready` cannot see that; only a
version surface can.

Live `TestClient`, same approach as `test_health_ready.py`. No DB involvement:
the endpoint reads environment variables and nothing else, which is the property
`test_version_does_not_touch_the_db` pins.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db import get_db
from app.main import app

_RENDER_VARS = ("RENDER_GIT_COMMIT", "RENDER_GIT_BRANCH", "RENDER_SERVICE_NAME")


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_render_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Render injects these in production; a dev machine might too. Clear them
    so the fallback tests below assert on a known-empty environment."""
    for var in _RENDER_VARS:
        monkeypatch.delenv(var, raising=False)


class TestVersionPayload:
    def test_reports_the_running_build(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("RENDER_GIT_COMMIT", "f337581ae73c927a0b52eeb1a00f08ee1e950d4f")
        monkeypatch.setenv("RENDER_GIT_BRANCH", "main")
        monkeypatch.setenv("RENDER_SERVICE_NAME", "clarumen-api")

        r = client.get("/api/version")

        assert r.status_code == 200
        assert r.json() == {
            "commit": "f337581ae73c",
            "branch": "main",
            "service": "clarumen-api",
        }

    def test_commit_is_shortened_to_12_chars(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("RENDER_GIT_COMMIT", "0123456789abcdef0123456789abcdef01234567")
        assert client.get("/api/version").json()["commit"] == "0123456789ab"

    def test_branch_is_reported_so_a_wrong_source_branch_is_visible(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The 2026-08-20 Blueprint incident: render.yaml edits were inert for a
        day because the Blueprint tracked `feat/cloud-migration` while services
        deployed from `main`. Nothing looked wrong. Reporting the branch is what
        makes that visible, so it is pinned rather than incidental."""
        monkeypatch.setenv("RENDER_GIT_BRANCH", "feat/cloud-migration")
        assert client.get("/api/version").json()["branch"] == "feat/cloud-migration"


class TestVersionFallbacks:
    def test_unset_env_yields_unknown_not_a_missing_key(self, client: TestClient) -> None:
        """Stable key set across environments — locally none of these are set.
        A payload that changes shape by environment is harder to assert on and
        harder to alert on than one with a known sentinel."""
        assert client.get("/api/version").json() == {
            "commit": "unknown",
            "branch": "unknown",
            "service": "unknown",
        }

    def test_empty_string_is_treated_as_unset(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Render sets these to "" rather than omitting them in some contexts;
        `or` handles that where `os.environ.get(k, "unknown")` would not."""
        for var in _RENDER_VARS:
            monkeypatch.setenv(var, "")
        body = client.get("/api/version").json()
        assert body == {"commit": "unknown", "branch": "unknown", "service": "unknown"}


def test_version_does_not_touch_the_db(client: TestClient) -> None:
    """Liveness-class endpoint. It must stay usable when Postgres is down —
    that is precisely when an operator is asking which build is running. The
    override raises if anything resolves `get_db`."""

    def _explode():
        raise AssertionError("/api/version must not depend on the database")

    app.dependency_overrides[get_db] = _explode
    try:
        assert client.get("/api/version").status_code == 200
    finally:
        app.dependency_overrides.pop(get_db, None)
