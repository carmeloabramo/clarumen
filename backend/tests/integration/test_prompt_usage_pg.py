"""Real-Postgres guard: every seeded prompt kind has a usage-registry entry,
and the /admin/prompts/usage endpoint returns well-formed rows.

Runs in the CI `backend-pg` job (marker `pg_integration`) after
`alembic upgrade head` has seeded prompt_templates. A new prompt kind that
ships without a prompt_usage entry fails here — same self-maintaining
inventory idea as tests/test_account_cascade.py.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.api.admin import prompt_usage
from app.db import SessionLocal
from app.services.prompt_usage import PROMPT_USAGE

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def test_every_seeded_kind_has_a_usage_entry(db) -> None:
    kinds = {row[0] for row in db.execute(text("SELECT kind FROM prompt_templates")).all()}
    assert kinds, "no prompt_templates seeded — did `alembic upgrade head` run?"
    missing = kinds - set(PROMPT_USAGE)
    assert not missing, (
        f"Seeded prompt kinds with no prompt_usage registry entry: {sorted(missing)}. "
        "Add each to app/services/prompt_usage.py:PROMPT_USAGE."
    )


def test_usage_endpoint_returns_stats_per_kind(db) -> None:
    out = prompt_usage(_=uuid4(), db=db)
    assert set(out) == set(PROMPT_USAGE)
    sample = out["assessment"]
    assert isinstance(sample.calls_30d, int) and sample.calls_30d >= 0
    assert isinstance(sample.avg_latency_ms, int) and sample.avg_latency_ms >= 0
    assert sample.shared is False  # 'assessor' backs only the assessment kind
    assert out["coach_system"].shared is True  # coach family shares agent='coach'
