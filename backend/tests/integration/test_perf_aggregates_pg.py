"""Real-Postgres tests for the Batch-4 aggregate rewrites (P1-12/13/14).

Runs ONLY in the CI `backend-pg` job (marker `pg_integration`): the
UNION ALL staleness probe and the case()/grouped-count rewrites can't be
exercised on the SQLite unit DB (the models use PG-UUID columns, so no
tables exist there). The unit suite covers the Python logic with stubs
(`tests/api/test_master_cv_staleness.py`); this file proves the SQL
actually executes on Postgres and that the numbers match a seeded
fixture.

Assumes migrations have been applied (`alembic upgrade head` runs as the
previous CI step).
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import event, text

from app.api.admin import account_metrics, usage_summary
from app.db import SessionLocal
from app.models.account import Account
from app.models.background import Education
from app.models.job import Job
from app.models.usage import LLMUsage
from app.services.strategy_utils import _account_deps_max_updated, _master_cv_is_stale

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


@pytest.fixture()
def account(db):
    a = Account(email=f"perf-it-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    yield a
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()  # cascades to jobs / usage / education


def test_account_deps_union_runs_and_stays_in_budget(db, account) -> None:
    """The P1-12 collapse on real Postgres: the UNION ALL executes, picks
    up a background-table edit, and a 5-slot staleness pass costs exactly
    ONE statement when the deps value is precomputed."""
    db.add(Education(account_id=account.id, institution="IT University"))
    db.commit()
    # commit() expires ORM instances; touching account.id inside the
    # measured block would lazy-refresh the accounts row and pollute the
    # count (caught by the second CI run). Pin the value first.
    aid = account.id

    statements: list[str] = []
    engine = db.get_bind()

    def _count(conn, cursor, statement, parameters, context, executemany):
        # Count real queries only: the engine runs pool_pre_ping, whose
        # bare "SELECT 1" on connection checkout is not part of the
        # staleness work being budgeted (first CI run counted it).
        s = statement.lstrip().upper()
        if s.startswith("SELECT") and "FROM" in s:
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", _count)
    try:
        deps_max = _account_deps_max_updated(db, aid)
        composed_long_ago = datetime.now(UTC) - timedelta(days=30)
        slot = lambda: SimpleNamespace(  # noqa: E731 - local fixture shorthand
            composed_at=composed_long_ago, role_ids=[], achievement_ids_by_role={}
        )
        results = [
            _master_cv_is_stale(db, aid, slot(), account_deps_max=deps_max)
            for _ in range(5)
        ]
    finally:
        event.remove(engine, "before_cursor_execute", _count)

    assert deps_max is not None, "education edit must surface through the union"
    assert results == [True] * 5, "deps newer than composed_at must mark stale"
    assert len(statements) == 1, (
        f"5-slot staleness pass issued {len(statements)} SELECTs, expected 1 "
        "(the precomputed UNION ALL probe) — the P1-12 fan-out is back"
    )


def test_admin_aggregates_match_seeded_fixture(db, account) -> None:
    """P1-14: the SQL push-down returns the same numbers the old Python
    loops produced, including the case()-summed ok/applied counters."""
    base = dict(model="claude-test", latency_ms=10)
    db.add_all([
        LLMUsage(account_id=account.id, agent="coach", input_tokens=100,
                 output_tokens=50, cost_cents=7, ok=True, **base),
        LLMUsage(account_id=account.id, agent="coach", input_tokens=200,
                 output_tokens=80, cost_cents=11, ok=False, **base),
        LLMUsage(account_id=account.id, agent="tailoring", input_tokens=300,
                 output_tokens=120, cost_cents=20, ok=True, **base),
    ])
    db.add_all([
        Job(account_id=account.id, raw_text="perf-it job a " + uuid4().hex,
            applied_at=datetime.now(UTC)),
        Job(account_id=account.id, raw_text="perf-it job b " + uuid4().hex),
    ])
    db.commit()

    m = account_metrics(account.id, _=uuid4(), db=db)
    assert m["llm"]["total_calls"] == 3
    assert m["llm"]["total_input_tokens"] == 600
    assert m["llm"]["total_output_tokens"] == 250
    assert m["llm"]["total_cost_cents"] == 38
    assert m["llm"]["success_rate"] == round(2 / 3, 3)
    assert m["llm"]["by_agent"][0] == {"agent": "coach", "calls": 2, "cost_cents": 18}
    assert m["llm"]["by_agent"][1] == {"agent": "tailoring", "calls": 1, "cost_cents": 20}
    assert m["jobs"]["total"] == 2
    assert m["jobs"]["applied"] == 1
    assert m["jobs"]["rejected"] == 0
    assert m["personality"] == []

    s = usage_summary(days=30, _=uuid4(), db=db)
    # Other tests' rows may share the window — assert at-least, plus exact
    # shape for this account's agents being present.
    assert s["totals"]["calls"] >= 3
    assert s["totals"]["cost_cents"] >= 38
    assert "coach" in s["by_agent"] and s["by_agent"]["coach"]["calls"] >= 2
    # >= comparison doubles as a type assertion: a None leaking through a
    # non-COALESCEd SUM would raise TypeError here (batch-4 postmortem).
    assert s["by_agent"]["coach"]["input_tokens"] >= 300
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    assert today in s["by_day"] and s["by_day"][today]["calls"] >= 3


def test_admin_metrics_empty_account_returns_zeros(db, account) -> None:
    """SQL SUM over zero rows is NULL — the COALESCEs must keep the old
    Python-loop zeros."""
    m = account_metrics(account.id, _=uuid4(), db=db)
    assert m["llm"]["total_calls"] == 0
    assert m["llm"]["total_cost_cents"] == 0
    assert m["llm"]["success_rate"] == 0.0
    assert m["llm"]["last_call_at"] is None
    assert m["jobs"] == {"total": 0, "applied": 0, "rejected": 0, "last_event_at": None}
