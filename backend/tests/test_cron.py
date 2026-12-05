"""Unit test for the maintenance cron entrypoint (A7, cloud migration).

`app.cron.run_maintenance` is the single body run both by the worker's
in-process daily loop (NAS/compose) and by the Render Cron Job
(`python -m app.cron`). It must run the auth-data retention sweep AND reap
expired rate-limit counters. retention.sweep touches Postgres-only tables, so
it's stubbed here; the rate-limit reap runs for real against the SQLite test DB.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app import cron
from app.db import SessionLocal, engine
from app.models.rate_limit import RateLimitCounter
from app.models.stripe_event import StripeEvent
from app.services import rate_limit as rl


@pytest.fixture
def rl_table():
    RateLimitCounter.__table__.create(bind=engine, checkfirst=True)
    # `run_maintenance` also reaps the Stripe webhook idempotency ledger, so the
    # table has to exist for the sweep to run. Created here rather than stubbing
    # the sweep out: the point of this test is that every step in the composite
    # actually executes, and a stub would hide a step that had stopped running.
    StripeEvent.__table__.create(bind=engine, checkfirst=True)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM rate_limit_counters"))
        conn.execute(text("DELETE FROM stripe_events"))
    yield
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM rate_limit_counters"))
        conn.execute(text("DELETE FROM stripe_events"))


def test_run_maintenance_runs_retention_and_reaps_counters(rl_table, monkeypatch) -> None:
    # Seed one dead-window counter row.
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO rate_limit_counters (scope, key, window_start, count) "
                "VALUES ('s', 'k', 1000000, 1)"
            )
        )

    called = {"retention": False}

    def fake_sweep(db, **_kw):
        called["retention"] = True
        return {"anonymised_events": 0, "deleted_sessions": 0}

    monkeypatch.setattr(cron.retention, "sweep", fake_sweep)
    # Freeze "now" well past the seeded window so it's reapable.
    monkeypatch.setattr(rl, "_now", lambda: 1_000_000 + 10_000)

    with SessionLocal() as db:
        cron.run_maintenance(db)

    assert called["retention"] is True
    with SessionLocal() as db:
        assert db.query(RateLimitCounter).count() == 0  # dead window reaped


def test_sweep_failure_still_runs_backup(monkeypatch) -> None:
    """A failing maintenance sweep must not skip the nightly backup."""
    from unittest.mock import MagicMock

    from app import cron

    calls: list[str] = []

    def boom(db) -> None:
        raise RuntimeError("sweep exploded")

    monkeypatch.setattr(cron, "SessionLocal", lambda: MagicMock())
    monkeypatch.setattr(cron, "run_maintenance", boom)
    monkeypatch.setattr(cron, "run_backup_step", lambda: calls.append("backup"))
    monkeypatch.setattr("app.observability.init_sentry", lambda name: False)

    cron.main()

    assert calls == ["backup"]
