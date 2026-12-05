"""Pure-Python half of the coach-memory fold watermark (migration 0224).

The sweep's SQL filter has a Python twin, `fold_is_due`, used by
`compact_coach_memory` as its idempotency gate. The real-Postgres side
(sweep selection, retries, backfill) is in
`tests/integration/test_coach_memory_fold_sweep_pg.py`.
"""

from __future__ import annotations

from types import SimpleNamespace

from app import cron
from app.agents.coach_memory import _serialise_session_for_compact, fold_is_due


def _session(messages, *, folded=None, synthesis=None, folded_synthesis=False):
    return SimpleNamespace(
        messages=messages,
        memory_folded_msgs=folded,
        synthesis=synthesis,
        memory_folded_synthesis=folded_synthesis,
        focus_notes="Thinking about a move into product",
    )


def _turn(text):
    return {"role": "user", "content": text}


def test_never_folded_session_with_messages_is_due():
    assert fold_is_due(_session([_turn("a")]))


def test_empty_never_folded_session_is_not_due():
    assert not fold_is_due(_session([]))


def test_session_with_nothing_new_since_its_fold_is_not_due():
    assert not fold_is_due(_session([_turn("a"), _turn("b")], folded=2))


def test_new_turns_after_a_fold_make_it_due():
    assert fold_is_due(_session([_turn("a"), _turn("b"), _turn("c")], folded=2))


def test_new_synthesis_after_a_fold_makes_it_due():
    s = _session([_turn("a")], folded=1, synthesis={"themes": ["x"]})
    assert fold_is_due(s)
    s.memory_folded_synthesis = True
    assert not fold_is_due(s)


def test_refold_sends_only_turns_after_the_watermark():
    s = _session([_turn("first thing"), _turn("second thing")])
    full = _serialise_session_for_compact(s)
    assert "first thing" in full and "focus_notes" in full

    tail = _serialise_session_for_compact(s, from_message=1)
    assert "second thing" in tail
    assert "first thing" not in tail
    assert "focus_notes" not in tail, "focus notes belong to the first fold only"


def test_fold_step_failure_never_escapes_the_cron(monkeypatch):
    """The fold sweep makes LLM calls; a provider outage must not fail the
    maintenance run whose sweeps have already committed."""

    def boom(db):
        raise RuntimeError("provider down")

    monkeypatch.setattr("app.agents.coach_memory.fold_pending_sessions", boom)

    class _DB:
        rolled_back = False

        def rollback(self):
            self.rolled_back = True

    db = _DB()
    cron.run_memory_fold_step(db)
    assert db.rolled_back
