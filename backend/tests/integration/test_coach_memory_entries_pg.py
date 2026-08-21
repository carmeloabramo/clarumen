"""Real-Postgres tests for migration 0193 (coach memory entries).

Two things ship in 0193 that nothing else exercises:

1. **The backfill.** CI's `backend-pg` job runs `alembic upgrade head` against a
   FRESH database, so `coach_memory` is empty and the backfill INSERT matches
   zero rows. The one statement in this migration that touches existing user
   data would otherwise reach production completely unrun. The SQL is exposed as
   `BACKFILL_SQL` on the migration module so it can be driven here with real rows.

2. **`downgrade()`.** CI only ever goes forward. CLAUDE.md requires every
   migration to carry a downgrade, and an untested one is discovered at exactly
   the moment it is needed. This walks 0193 → 0192 → 0193 and asserts the schema
   round-trips.

Both need real Postgres: JSONB, `gen_random_uuid()`, `ON DELETE CASCADE`
enforcement and `btrim` are all Postgres-only or unenforced under the SQLite the
default suite runs on.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.db import SessionLocal
from app.models.account import Account
from app.models.coach_memory import CoachMemory, CoachMemoryEntry

pytestmark = pytest.mark.pg_integration

_BACKEND = Path(__file__).resolve().parents[2]


def _migration_0193():
    path = _BACKEND / "alembic" / "versions" / "0193_coach_memory_entries.py"
    spec = importlib.util.spec_from_file_location("_m0193", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["_m0193"] = module
    spec.loader.exec_module(module)
    return module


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
    acct = Account(email=f"cm-entries-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    # Capture the id as a plain value BEFORE yielding. After the commit the ORM
    # object is expired, so reading `acct.id` in teardown re-loads it — and the
    # cascade test deletes that row on purpose, which turns the teardown read
    # into ObjectDeletedError. Holding the UUID keeps teardown independent of
    # whether the test removed the row.
    account_id = acct.id
    yield acct
    db.rollback()
    db.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": str(account_id)})
    db.commit()


# ── Backfill ─────────────────────────────────────────────────────────────────


def test_backfill_creates_one_legacy_entry_and_is_idempotent(db, account):
    m = _migration_0193()
    db.add(
        CoachMemory(
            id=uuid4(),
            account_id=account.id,
            context="coach",
            digest_md="## Threads\n- Weighing a pivot into product",
            source_session_ids=[str(uuid4())],
            entry_source_session_ids=[],
        )
    )
    db.commit()

    db.execute(text(m.BACKFILL_SQL))
    db.commit()

    entries = list(
        db.execute(
            CoachMemoryEntry.__table__.select().where(
                CoachMemoryEntry.account_id == account.id
            )
        )
    )
    assert len(entries) == 1, "one legacy entry per non-empty digest"
    row = entries[0]
    assert row.text.startswith(m.LEGACY_PREFIX), "backfilled text must carry the legacy marker"
    assert "Weighing a pivot into product" in row.text, "digest content must survive"
    assert row.pinned is False

    # Re-running must add nothing — the migration can be replayed, and a partial
    # deploy could genuinely run it twice.
    db.execute(text(m.BACKFILL_SQL))
    db.commit()
    again = db.execute(
        text("SELECT count(*) FROM coach_memory_entries WHERE account_id = :a"),
        {"a": str(account.id)},
    ).scalar()
    assert again == 1, "backfill must be idempotent"


def test_backfill_skips_empty_digests(db, account):
    m = _migration_0193()
    db.add(
        CoachMemory(
            id=uuid4(),
            account_id=account.id,
            context="coach",
            digest_md="   ",
            source_session_ids=[],
            entry_source_session_ids=[],
        )
    )
    db.commit()

    db.execute(text(m.BACKFILL_SQL))
    db.commit()

    count = db.execute(
        text("SELECT count(*) FROM coach_memory_entries WHERE account_id = :a"),
        {"a": str(account.id)},
    ).scalar()
    assert count == 0, "a whitespace-only digest is not memory worth carrying forward"


# ── GDPR erasure ─────────────────────────────────────────────────────────────


def test_deleting_an_account_cascades_to_entries(db, account):
    """Art. 17 leaves no residue. `tests/test_account_cascade.py` proves the
    ondelete is DECLARED; only real Postgres proves it is ENFORCED."""
    db.add(
        CoachMemoryEntry(
            id=uuid4(),
            account_id=account.id,
            context="_core",
            text="Cannot relocate — kids in school",
            pinned=True,
            source_session_ids=[],
        )
    )
    db.commit()

    # Same reason as the fixture: hold the id before the row goes away.
    account_id = account.id
    db.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": str(account_id)})
    db.commit()

    left = db.execute(
        text("SELECT count(*) FROM coach_memory_entries WHERE account_id = :a"),
        {"a": str(account_id)},
    ).scalar()
    assert left == 0, "entries must not outlive the account"


# ── Downgrade ────────────────────────────────────────────────────────────────


def _alembic(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=_BACKEND,
        capture_output=True,
        text=True,
    )


def test_downgrade_then_upgrade_round_trips():
    """0193 → 0192 → 0193. CI only ever migrates forward, so without this the
    downgrade path ships unrun — and a downgrade is needed precisely when
    something has already gone wrong.

    Runs last-ish by filename and restores the schema on the way out, so later
    tests in the same session still see `coach_memory_entries`. A failure here
    leaves the DB at 0192 and will cascade loudly, which is the correct signal.
    """
    down = _alembic("downgrade", "0192")
    assert down.returncode == 0, f"downgrade to 0192 failed:\n{down.stderr}"

    db = SessionLocal()
    try:
        exists = db.execute(
            text("SELECT to_regclass('public.coach_memory_entries')")
        ).scalar()
        assert exists is None, "downgrade must drop coach_memory_entries"
        col = db.execute(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name='coach_memory' AND column_name='entry_source_session_ids'"
            )
        ).scalar()
        assert col == 0, "downgrade must drop entry_source_session_ids"
        kind = db.execute(
            text("SELECT count(*) FROM prompt_templates WHERE kind = 'coach_memory_compact_ops'")
        ).scalar()
        assert kind == 0, "downgrade must remove the ops prompt kind"
        # The old kind must survive a downgrade — old code depends on it.
        old_kind = db.execute(
            text("SELECT count(*) FROM prompt_templates WHERE kind = 'coach_memory_compact'")
        ).scalar()
        assert old_kind == 1, "downgrade must NOT touch the v2 prompt kind"
    finally:
        db.close()

    up = _alembic("upgrade", "head")
    assert up.returncode == 0, f"re-upgrade to head failed:\n{up.stderr}"

    db = SessionLocal()
    try:
        exists = db.execute(
            text("SELECT to_regclass('public.coach_memory_entries')")
        ).scalar()
        assert exists is not None, "re-upgrade must restore coach_memory_entries"
    finally:
        db.close()
