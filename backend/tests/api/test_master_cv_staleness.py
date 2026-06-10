"""Unit tests for `_master_cv_is_stale` + `_account_deps_stmt` in
`app.services.strategy_utils` (moved out of `app.api.strategy` in the
Batch 5 / P1-15 extraction).

Structure changed 2026-06-10 (improvement report P1-12): the eight
account-level dependency probes collapsed into ONE `UNION ALL` query
(`_account_deps_max_updated`), with loop callers precomputing the value
once via the `account_deps_max` kwarg. The per-slot role/achievement
probes remain separate.

Coverage strategy after the collapse:
- `_master_cv_is_stale` logic is tested with the same Session-stub seam
  as before (`_StubDB` popping canned scalars), but the queue is now:
      0. account-deps MAX (only when `account_deps_max` is not passed)
      1. roles MAX        (only when role_ids non-empty)
      2. achievements MAX (only when achievement ids present)
- The eight-source COMPLETENESS guard (the old per-position tests) moved
  to the compiled SQL of `_account_deps_stmt`: positional stubbing can't
  distinguish sources inside a single UNION ALL, and the SQLite test DB
  can't create the PG-UUID tables for a seeded-data variant. Dropping a
  table from the union now fails `test_account_deps_union_covers_all_sources`.
"""
from __future__ import annotations

from collections import deque
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy.dialects import postgresql

from app.services.strategy_utils import _account_deps_stmt, _master_cv_is_stale

COMPOSED_AT = datetime(2026, 5, 1, 12, 0, 0, tzinfo=UTC)
BEFORE = COMPOSED_AT - timedelta(days=1)
AFTER = COMPOSED_AT + timedelta(days=1)


def _row(
    composed_at: datetime | None = COMPOSED_AT,
    role_ids: list | None = None,
    ach: dict | None = None,
) -> SimpleNamespace:
    """Fake MasterCV row — only the attributes the function reads."""
    return SimpleNamespace(
        composed_at=composed_at,
        role_ids=role_ids or [],
        achievement_ids_by_role=ach or {},
    )


class _StubDB:
    """Session stub: each `db.execute(...).scalar_one_or_none()` pops the
    next canned value off the queue. `assert_exhausted()` catches refactors
    that short-circuit earlier than intended and silently skip a check."""

    def __init__(self, scalars: list[datetime | None]) -> None:
        self._queue: deque = deque(scalars)

    def execute(self, _stmt):
        return SimpleNamespace(scalar_one_or_none=self._queue.popleft)

    def assert_exhausted(self) -> None:
        assert not self._queue, f"queue not exhausted — {len(self._queue)} unread scalar(s) remain"


# ── never-composed short-circuit ─────────────────────────────────────────────


def test_never_composed_returns_false_without_any_query() -> None:
    db = _StubDB([])  # empty queue would crash if execute() is called
    assert _master_cv_is_stale(db, uuid4(), _row(composed_at=None)) is False


# ── account-level deps via the internal helper (kwarg omitted) ──────────────


def test_deps_in_past_returns_false() -> None:
    db = _StubDB([BEFORE])
    assert _master_cv_is_stale(db, uuid4(), _row()) is False
    db.assert_exhausted()


def test_deps_missing_returns_false() -> None:
    db = _StubDB([None])
    assert _master_cv_is_stale(db, uuid4(), _row()) is False
    db.assert_exhausted()


def test_deps_change_marks_stale() -> None:
    db = _StubDB([AFTER])
    assert _master_cv_is_stale(db, uuid4(), _row()) is True


# ── precomputed account_deps_max (the list_master_cvs path) ─────────────────


def test_precomputed_deps_skip_the_query_entirely() -> None:
    """With the kwarg passed, NO account-level query fires — the empty
    queue would raise if it did."""
    db = _StubDB([])
    assert _master_cv_is_stale(db, uuid4(), _row(), account_deps_max=AFTER) is True
    assert _master_cv_is_stale(db, uuid4(), _row(), account_deps_max=BEFORE) is False
    assert _master_cv_is_stale(db, uuid4(), _row(), account_deps_max=None) is False


# ── per-slot probes still fire after a clean deps check ─────────────────────


def test_role_change_marks_stale() -> None:
    db = _StubDB([BEFORE, AFTER])  # deps clean, roles trip
    assert _master_cv_is_stale(db, uuid4(), _row(role_ids=[uuid4()])) is True
    db.assert_exhausted()


def test_achievement_change_marks_stale() -> None:
    db = _StubDB([BEFORE, AFTER])  # deps clean, achievements trip
    row = _row(ach={"r1": [str(uuid4())]})
    assert _master_cv_is_stale(db, uuid4(), row) is True
    db.assert_exhausted()


def test_clean_slot_with_selections_consumes_all_probes() -> None:
    db = _StubDB([BEFORE, BEFORE, BEFORE])  # deps + roles + achievements
    row = _row(role_ids=[uuid4()], ach={"r1": [str(uuid4())]})
    assert _master_cv_is_stale(db, uuid4(), row) is False
    db.assert_exhausted()


# ── union completeness (replaces the old eight positional tests) ────────────

# Every table that feeds _strategy_context and therefore a composed CV.
# A refactor that drops one from the union breaks staleness silently for
# that dependency — this list is the contract.
_EXPECTED_TABLES = (
    "positioning_docs",
    "career_base_docs",
    "education",
    "credentials",
    "volunteering",
    "publications",
    "patents",
    "interests",
)


def test_account_deps_union_covers_all_sources() -> None:
    sql = str(_account_deps_stmt(uuid4()).compile(dialect=postgresql.dialect()))
    missing = [t for t in _EXPECTED_TABLES if t not in sql]
    assert not missing, (
        f"_account_deps_stmt no longer probes: {missing}. Each table feeds "
        "_strategy_context and must stay in the staleness union."
    )
    assert sql.count("UNION ALL") == len(_EXPECTED_TABLES) - 1
