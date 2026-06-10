"""Gating + rendering tests for the Batch 7 coach data-flow blocks
(C-P1-7 pipeline summary, C-P1-8 mock-interview recap) in
`_strategy_context`.

Same seam as `test_strategy_context_personality.py`: the REAL
`_strategy_context` runs end to end against a fake session that returns
controlled rows only for the queries under test and a permissive empty
default for everything else. The fake dispatches on the select's first
column description (entity selects vs named-column aggregates), so the
three distinct Job-shaped queries (offers entity select / status counts
/ top-fit titles / max-updated scalar) route independently.

The two invariants that matter:
1. GATING — with no active jobs / no completed mock session, neither
   header renders, so the strategy block (and therefore the prompt-cache
   key) is byte-identical to the pre-Batch-7 output for those accounts.
2. AGGREGATES ONLY — job raw_text and the mock interview's question and
   answer transcripts must never reach the rendered context.
"""
from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

from app.agents import _strategy_context
from app.models.mock_interview import MockInterviewSession, MockInterviewTurn

ACCOUNT_ID = uuid4()

_ACCOUNT_STUB = SimpleNamespace(
    name="Test User",
    email="test@example.com",
    phone=None,
    location=None,
    linkedin_url=None,
    website=None,
)


class _FakeResult:
    def __init__(self, rows):
        self._rows = list(rows)

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._rows[0] if self._rows else None


class _FakeSession:
    """Returns controlled rows for the pipeline/mock queries, empty for
    everything else. Job-shaped queries are disambiguated by the first
    column description's name: 'Job' (whole-entity offers select),
    'status' (grouped counts), 'title' (top-fit titles), and anything
    max-shaped (last-activity scalar)."""

    def __init__(
        self,
        *,
        status_counts=(),
        titles=(),
        last_activity=None,
        mock_session=None,
        mock_turns=(),
    ):
        self._status_counts = list(status_counts)
        self._titles = list(titles)
        self._last_activity = last_activity
        self._mock_session = mock_session
        self._mock_turns = list(mock_turns)

    def execute(self, stmt):  # noqa: ANN001
        try:
            descs = stmt.column_descriptions
            entity = descs[0]["entity"]
            name = descs[0]["name"]
        except (AttributeError, IndexError, KeyError, TypeError):
            return _FakeResult([])
        if entity is MockInterviewSession:
            return _FakeResult([self._mock_session] if self._mock_session else [])
        if entity is MockInterviewTurn:
            return _FakeResult(self._mock_turns)
        if name == "status":
            return _FakeResult(self._status_counts)
        if name == "title":
            return _FakeResult(self._titles)
        if name.startswith("max"):
            return _FakeResult([self._last_activity] if self._last_activity else [])
        return _FakeResult([])

    def get(self, model, pk):  # noqa: ANN001
        return _ACCOUNT_STUB


def test_no_pipeline_no_mock_renders_neither_block() -> None:
    """Cache stability: accounts outside both scenarios get a context
    with neither header — byte-identical to the pre-Batch-7 block."""
    ctx = _strategy_context(_FakeSession(), ACCOUNT_ID)
    assert "## Job pipeline summary" not in ctx
    assert "## Latest mock-interview recap" not in ctx


def test_pipeline_block_renders_aggregates_only() -> None:
    ctx = _strategy_context(
        _FakeSession(
            status_counts=[("applied", 2), ("interview", 1)],
            titles=["Staff Engineer", "Platform Lead"],
            last_activity=datetime(2026, 6, 8, 14, 30, tzinfo=UTC),
        ),
        ACCOUNT_ID,
    )
    assert "## Job pipeline summary (aggregates)" in ctx
    assert "applied: 2 · interview: 1" in ctx
    assert "top-fit active titles: Staff Engineer; Platform Lead" in ctx
    # Absolute DATE, not a relative phrase — relative would change bytes
    # per-render and thrash the prompt cache.
    assert "last pipeline activity: 2026-06-08" in ctx
    assert "14:30" not in ctx


def test_mock_recap_renders_themes_never_transcripts() -> None:
    session = SimpleNamespace(
        id=uuid4(),
        completed_at=datetime(2026, 6, 9, 9, 0, tzinfo=UTC),
    )
    turns = [
        SimpleNamespace(
            idx=0,
            question="Tell me about a time you led a migration under deadline.",
            answer="SECRET-ANSWER-TEXT about the migration I led.",
            score=4,
            feedback_json={"gaps": ["No quantified outcome in the close"]},
        ),
        SimpleNamespace(
            idx=1,
            question="Describe a conflict with a stakeholder.",
            answer="SECRET-ANSWER-TEXT about the stakeholder fight.",
            score=2,
            feedback_json={"gaps": ["Story stayed in Situation — Action never named"]},
        ),
    ]
    ctx = _strategy_context(
        _FakeSession(mock_session=session, mock_turns=turns), ACCOUNT_ID
    )
    assert "## Latest mock-interview recap (themes)" in ctx
    assert "completed: 2026-06-09" in ctx
    assert "questions answered: 2" in ctx
    assert "average answer score: 3.0/5" in ctx
    assert "- No quantified outcome in the close" in ctx
    assert "- Story stayed in Situation — Action never named" in ctx
    # The transcripts must never reach the context.
    assert "SECRET-ANSWER-TEXT" not in ctx
    assert "Tell me about a time" not in ctx


def test_gap_themes_capped_at_five() -> None:
    session = SimpleNamespace(id=uuid4(), completed_at=datetime(2026, 6, 9, tzinfo=UTC))
    turns = [
        SimpleNamespace(
            idx=i,
            question="q",
            answer="a",
            score=3,
            feedback_json={"gaps": [f"gap-{i}-a", f"gap-{i}-b"]},
        )
        for i in range(4)
    ]
    ctx = _strategy_context(
        _FakeSession(mock_session=session, mock_turns=turns), ACCOUNT_ID
    )
    rendered = [line for line in ctx.splitlines() if line.startswith("- gap-")]
    assert len(rendered) == 5, "gap themes must cap at 5 to bound the block size"
