"""Real-Postgres tests for migration 0202 (cv provenance).

The seed of the new prompt kind with its Haiku pin, the JSONB column, and
the downgrade round-trip are all invisible to the SQLite default suite.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from app.db import SessionLocal

pytestmark = pytest.mark.pg_integration

_BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def _seeded(db) -> int:
    return db.execute(
        text("SELECT count(*) FROM prompt_templates WHERE kind = 'cv_provenance'")
    ).scalar()


def _columns(db, table: str) -> set[str]:
    rows = db.execute(
        text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"),
        {"t": table},
    ).all()
    return {r[0] for r in rows}


def test_prompt_seeded_with_haiku_pinned(db):
    row = db.execute(
        text("SELECT model, version FROM prompt_templates WHERE kind = 'cv_provenance'")
    ).one()
    # Seeded on Haiku 4.5 (pinned in the INSERT: the 0065→0066 lesson); 0272 moved it.
    assert row[0] == "claude-haiku-5-5", "the 0065→0066 lesson: pin in the INSERT"
    assert row[1] == 1


def test_column_present(db):
    assert "cv_provenance" in _columns(db, "jobs")


def test_downgrade_and_upgrade_round_trip(db):
    db.close()
    subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0201"], cwd=_BACKEND, check=True)
    try:
        s = SessionLocal()
        try:
            assert "cv_provenance" not in _columns(s, "jobs")
            assert _seeded(s) == 0
        finally:
            s.close()
    finally:
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=_BACKEND, check=True
        )
    s = SessionLocal()
    try:
        assert "cv_provenance" in _columns(s, "jobs")
        assert _seeded(s) == 1
    finally:
        s.close()
