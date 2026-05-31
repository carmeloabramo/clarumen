"""Unit tests for `_master_cv_is_stale` in `app.api.strategy`.

The function dispatches one `db.execute(...).scalar_one_or_none()` per
dependency and early-returns on the first one newer than `composed_at`.
We stub the Session at that seam — same primitive as `test_spend_anomaly.py`
and `test_quotas.py` — and feed it a queue of canned scalar results matching
the call order. No psycopg2 dependency; pure logic coverage.

Call order with `role_ids = []` and `achievement_ids_by_role = {}` (used
throughout this file so the role/achievement branches are skipped):

    0. PositioningDoc.updated_at
    1. CareerBaseDoc.updated_at
    2. MAX(Education.updated_at)
    3. MAX(Credential.updated_at)
    4. MAX(Volunteering.updated_at)
    5. MAX(Publication.updated_at)
    6. MAX(Patent.updated_at)
    7. MAX(Interest.updated_at)

`_StubDB.assert_exhausted()` is called on the no-trip baselines to catch
the failure mode where a future refactor short-circuits early and
silently bypasses a dependency check.
"""
from __future__ import annotations

from collections import deque
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from app.api.strategy import _master_cv_is_stale


COMPOSED_AT = datetime(2026, 5, 1, 12, 0, 0, tzinfo=UTC)
BEFORE = COMPOSED_AT - timedelta(days=1)
AFTER = COMPOSED_AT + timedelta(days=1)

QUEUE_LEN = 8  # number of scalar queries when no roles/achievements are selected


def _row(composed_at: datetime | None = COMPOSED_AT) -> SimpleNamespace:
    """Fake MasterCV row — only the attributes the function reads."""
    return SimpleNamespace(
        composed_at=composed_at,
        role_ids=[],
        achievement_ids_by_role={},
    )


def _stale_at(pos: int) -> list[datetime | None]:
    """Build a queue with AFTER at `pos`, BEFORE elsewhere. Makes the
    positional intent obvious at the call site (no hand-rolled lists).
    The function should early-return at `pos`, so the queue need only be
    populated up to and including that position — extra BEFOREs are
    harmless."""
    return [AFTER if i == pos else BEFORE for i in range(QUEUE_LEN)]


class _StubDB:
    """Session stub: each `db.execute(...).scalar_one_or_none()` pops the
    next canned value off the queue. Matches the call order documented at
    the top of this file. `assert_exhausted()` verifies the function
    consumed every queued value — catches refactors that short-circuit
    earlier than intended and silently skip a dependency check."""

    def __init__(self, scalars: list[datetime | None]) -> None:
        self._queue: deque = deque(scalars)

    def execute(self, _stmt):
        return SimpleNamespace(scalar_one_or_none=self._queue.popleft)

    def assert_exhausted(self) -> None:
        assert not self._queue, f"queue not exhausted — {len(self._queue)} unread scalar(s) remain"


# ── never-composed short-circuit ─────────────────────────────────────────────


def test_never_composed_returns_false_without_any_query() -> None:
    """`composed_at is None` returns False immediately; no SQL fired."""
    db = _StubDB([])  # empty queue would crash if execute() is called
    assert _master_cv_is_stale(db, uuid4(), _row(composed_at=None)) is False


# ── all dependencies older than composed_at ──────────────────────────────────


def test_all_dependencies_in_past_returns_false() -> None:
    """Every dependency older than `composed_at` → not stale, every query consumed."""
    db = _StubDB([BEFORE] * QUEUE_LEN)
    assert _master_cv_is_stale(db, uuid4(), _row()) is False
    db.assert_exhausted()


def test_all_dependencies_missing_returns_false() -> None:
    """Nullable dependencies (None scalars) must not crash and must not trip."""
    db = _StubDB([None] * QUEUE_LEN)
    assert _master_cv_is_stale(db, uuid4(), _row()) is False
    db.assert_exhausted()


# ── per-dependency staleness ─────────────────────────────────────────────────
# Each test puts AFTER at one position in the queue. The function should
# early-return True at that step. `_stale_at(N)` keeps the positional
# intent obvious without seven hand-rolled lists.


def test_positioning_change_marks_stale() -> None:
    assert _master_cv_is_stale(_StubDB(_stale_at(0)), uuid4(), _row()) is True


def test_career_base_doc_change_marks_stale() -> None:
    assert _master_cv_is_stale(_StubDB(_stale_at(1)), uuid4(), _row()) is True


def test_education_change_marks_stale() -> None:
    assert _master_cv_is_stale(_StubDB(_stale_at(2)), uuid4(), _row()) is True


def test_credential_change_marks_stale() -> None:
    assert _master_cv_is_stale(_StubDB(_stale_at(3)), uuid4(), _row()) is True


def test_volunteering_change_marks_stale() -> None:
    assert _master_cv_is_stale(_StubDB(_stale_at(4)), uuid4(), _row()) is True


def test_publication_change_marks_stale() -> None:
    assert _master_cv_is_stale(_StubDB(_stale_at(5)), uuid4(), _row()) is True


def test_patent_change_marks_stale() -> None:
    assert _master_cv_is_stale(_StubDB(_stale_at(6)), uuid4(), _row()) is True


def test_interest_change_marks_stale() -> None:
    assert _master_cv_is_stale(_StubDB(_stale_at(7)), uuid4(), _row()) is True
