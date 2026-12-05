"""Migration 0223: prompt history keeps the current version and the two before
it, and the deprecated `coach_memory_compact` kind is gone.

The cap is a trigger on `prompt_templates` (fires when `version` changes), so
it holds for Admin -> Prompts saves, reverts and audit migrations alike.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import SessionLocal

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _versions(db, template_id) -> list[int]:
    rows = db.execute(
        text(
            "SELECT version FROM prompt_template_versions "
            "WHERE template_id = :t ORDER BY version"
        ),
        {"t": template_id},
    )
    return [r[0] for r in rows]


def _new_template(db) -> str:
    tid = str(uuid4())
    db.execute(
        text(
            "INSERT INTO prompt_templates (id, kind, content, version) "
            "VALUES (:id, :k, 'v1', 1)"
        ),
        {"id": tid, "k": f"cap_test_{tid[:8]}"},
    )
    return tid


def _admin_style_edit(db, tid: str, new_version: int) -> None:
    """What Admin -> Prompts does: archive the current body, bump version."""
    db.execute(
        text(
            "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
            "SELECT gen_random_uuid(), id, kind, version, content "
            "FROM prompt_templates WHERE id = :t"
        ),
        {"t": tid},
    )
    db.execute(
        text("UPDATE prompt_templates SET version = :v, content = :c WHERE id = :t"),
        {"t": tid, "v": new_version, "c": f"v{new_version}"},
    )


def test_history_is_capped_at_two_prior_versions(db) -> None:
    tid = _new_template(db)
    for v in range(2, 7):
        _admin_style_edit(db, tid, v)
    # Current is v6 (on the template row); v4 and v5 stay in the history.
    assert _versions(db, tid) == [4, 5]


def test_migration_style_rows_keep_current_and_two_prior(db) -> None:
    tid = _new_template(db)
    for v in range(1, 6):
        db.execute(
            text(
                "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
                "SELECT gen_random_uuid(), id, kind, :v, :c FROM prompt_templates WHERE id = :t "
                "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
            ),
            {"t": tid, "v": v, "c": f"v{v}"},
        )
        db.execute(
            text("UPDATE prompt_templates SET version = :v, content = :c WHERE id = :t"),
            {"t": tid, "v": v, "c": f"v{v}"},
        )
    assert _versions(db, tid) == [3, 4, 5]


def test_newer_rows_survive_a_local_downgrade(db) -> None:
    tid = _new_template(db)
    for v in range(2, 5):
        _admin_style_edit(db, tid, v)
    db.execute(
        text(
            "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
            "SELECT gen_random_uuid(), id, kind, 4, 'v4' FROM prompt_templates WHERE id = :t"
        ),
        {"t": tid},
    )
    db.execute(text("UPDATE prompt_templates SET version = 3 WHERE id = :t"), {"t": tid})
    assert _versions(db, tid) == [2, 3, 4]


def test_live_history_is_already_pruned(db) -> None:
    over = db.execute(
        text(
            "SELECT count(*) FROM prompt_template_versions v "
            "JOIN prompt_templates t ON t.id = v.template_id "
            "WHERE v.version < t.version - 2"
        )
    ).scalar()
    assert over == 0


def test_coach_memory_compact_is_retired(db) -> None:
    n = db.execute(
        text("SELECT count(*) FROM prompt_templates WHERE kind = 'coach_memory_compact'")
    ).scalar()
    assert n == 0
    ops = db.execute(
        text("SELECT count(*) FROM prompt_templates WHERE kind = 'coach_memory_compact_ops'")
    ).scalar()
    assert ops == 1
