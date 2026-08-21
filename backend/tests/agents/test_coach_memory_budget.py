"""Truncation must never overwrite a coach memory digest (2026-08-21).

Production fired:

    [warning] llm.call truncated agent=coach_memory_compact
              out_tokens=1500 max_tokens=1500

That warning was not benign. The compactor's prompt emits ``===CORE===`` then
``===CONTEXT===``, and ``max_tokens`` cuts the **tail** — so a truncated response
loses the ``===CONTEXT===`` marker entirely. ``_split_core_context`` then takes
its v1-compatibility branch and cannot tell a truncated v2 output from a
legitimate v1 one, returning ``(None, <the CORE text>)``. The caller wrote that
into the per-CONTEXT digest, mid-sentence, and left the core row stale. The
digest is injected into every subsequent coach turn *and* fed back as
``prior_digest`` next compaction, so it compounded.

The cap was already exceeded when this fired: the largest live context digest
was 4,727 chars (~1,181 tokens) against a 1,500-token ceiling shared with a
~410-token core section.

`test_truncated_split_misattributes_core_as_context` pins the *reason* the guard
exists, so a future tidy-up of `_split_core_context` cannot quietly reopen it.
"""

from __future__ import annotations

import uuid

import pytest

from app.agents import coach_memory
from app.agents.coach_memory import (
    _COMPACT_MAX_TOKENS,
    _CONTEXT_SENTINEL,
    _CORE_SENTINEL,
    _split_core_context,
    compact_coach_memory,
)

_PRIOR_DIGEST = "## Threads\n- Weighing a pivot into product\n- Blocker: comp expectations"
_PRIOR_SOURCES = ["11111111-1111-1111-1111-111111111111"]


# ── The mechanism the guard defends against ──────────────────────────────────


def test_truncated_split_misattributes_core_as_context():
    """A response cut before ``===CONTEXT===`` yields core text as the CONTEXT
    digest. This is the corruption; the guard in `compact_coach_memory` exists
    because this split cannot detect it."""
    truncated = (
        f"{_CORE_SENTINEL}\n"
        "Senior ops lead, 12 yrs. Values autonomy over title, energised by systems"
    )

    core, context_digest = _split_core_context(truncated)

    assert core is None, "no core is returned — the core row would go stale"
    assert "Senior ops lead" in context_digest, (
        "the CORE text lands in the CONTEXT digest — persisting this is the bug"
    )
    assert _CONTEXT_SENTINEL not in truncated


def test_compact_max_tokens_has_headroom_over_measured_usage():
    """~1,600 tokens were measured in production against a 1,500 ceiling."""
    assert _COMPACT_MAX_TOKENS >= 2500, (
        "measured production need was ~1,600 tokens and grows with each session; "
        f"{_COMPACT_MAX_TOKENS} leaves too little headroom"
    )


# ── The persist decision ─────────────────────────────────────────────────────


class _FakeRow:
    """Stand-in for the CoachMemory container row."""

    def __init__(self):
        self.digest_md = _PRIOR_DIGEST
        self.source_session_ids = list(_PRIOR_SOURCES)


class _FakeSession:
    """Enough SQLAlchemy Session surface for compact_coach_memory's happy path."""

    def __init__(self, row, core_row=None):
        self._results = [row, core_row]
        self.commits = 0
        self.added = []

    def execute(self, *_a, **_kw):
        value = self._results.pop(0) if self._results else None

        class _Result:
            def scalar_one_or_none(self_inner):
                return value

        return _Result()

    def commit(self):
        self.commits += 1

    def refresh(self, *_a, **_kw):
        pass

    def add(self, obj):
        self.added.append(obj)


class _FakeClosedSession:
    def __init__(self, account_id):
        self.id = uuid.uuid4()
        self.account_id = account_id
        self.focus_notes = "Deciding whether to stay"
        self.messages = [{"role": "user", "content": "I keep going back and forth on this."}]
        self.synthesis = None


@pytest.fixture
def patched_prompt(monkeypatch):
    monkeypatch.setattr(coach_memory, "get_prompt", lambda _db, _kind: "SYSTEM PROMPT")


def _run(monkeypatch, *, truncated: bool, output: str):
    """Drive compact_coach_memory with a stubbed `call`, returning (row, db)."""
    account_id = uuid.uuid4()
    row = _FakeRow()
    db = _FakeSession(row, core_row=None)
    closed = _FakeClosedSession(account_id)

    def _fake_call(*_a, **kwargs):
        meta = kwargs.get("meta")
        if meta is not None:
            meta.update(
                {"truncated": truncated, "out_tokens": 3000, "max_tokens": 3000,
                 "stop_reason": "max_tokens" if truncated else "end_turn"}
            )
        return output

    monkeypatch.setattr(coach_memory, "call", _fake_call)
    result = compact_coach_memory(db, account_id, "coach", closed)
    return result, row, db


def test_truncated_compaction_leaves_prior_digest_untouched(monkeypatch, patched_prompt):
    """The core regression. Without the guard this writes core text into the
    context digest, mid-sentence, and that corruption then compounds."""
    _, row, db = _run(
        monkeypatch,
        truncated=True,
        output=f"{_CORE_SENTINEL}\nSenior ops lead, 12 yrs, values autonomy over",
    )

    assert row.digest_md == _PRIOR_DIGEST, "a truncated response must not overwrite the digest"
    assert db.commits == 0, "nothing should be committed on the truncated path"


def test_truncated_compaction_is_not_marked_as_folded(monkeypatch, patched_prompt):
    """Most damaging if missed. If the session id were appended, the idempotency
    check would skip it on every later close — that session's content would be
    lost from memory permanently, even after the cap is raised."""
    _, row, _ = _run(
        monkeypatch,
        truncated=True,
        output=f"{_CORE_SENTINEL}\nSenior ops lead, 12 yrs, values autonomy over",
    )

    assert row.source_session_ids == _PRIOR_SOURCES, (
        "a truncated compaction must remain retryable — appending the session id "
        "would silently drop it from memory forever"
    )


def test_untruncated_compaction_still_updates(monkeypatch, patched_prompt):
    """The guard must not block the happy path — the regression a naive fix causes."""
    fresh = "Weighing product pivot; comp is the blocker."
    _, row, db = _run(
        monkeypatch,
        truncated=False,
        output=f"{_CORE_SENTINEL}\nSenior ops lead.\n{_CONTEXT_SENTINEL}\n{fresh}",
    )

    assert row.digest_md == fresh
    assert len(row.source_session_ids) == len(_PRIOR_SOURCES) + 1
    assert db.commits >= 1
