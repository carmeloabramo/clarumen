"""End-to-end verification that the battery v2 signals reach the coach.

The coach's only window onto personality data is the `_strategy_context`
block — so "the coach picks up the signals" is verified by calling the
REAL `_strategy_context` against a controlled fake session and asserting
the rendered markdown. This is not a copy of the rendering logic: the
actual function runs end to end (contact block, docs, personality,
background, mood — everything), with the fake returning rows only for
`PersonalityResult` and a permissive empty default for every other query.

Covers (2026-06-06 battery v2 + deep profile + postmortem dedup):
- wip top-3 work values line, ordered, no bottom-of-list rendering
- work_agency self-efficacy line + scaffold/push reading guide
- deep-profile facet line (C1 leading) + divergence reading guide
- the work_agency line SUPPRESSED when deep facets exist (C1 dedup)
- no personality header at all when no rows (cache stability)
"""
from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

from app.agents import _strategy_context
from app.models.strategy import PersonalityResult

ACCOUNT_ID = uuid4()


# Real-shaped Account stub (2026-06-06 review): the previous permissive
# attribute-sink passed blind through the whole contact block, hiding any
# regression there. Plausible values make the contact lines render, and a
# dedicated assertion below pins them.
_ACCOUNT_STUB = SimpleNamespace(
    name="Test User",
    email="test@example.com",
    phone="+39 000 000000",
    location="Milan, IT",
    linkedin_url="https://linkedin.com/in/test",
    website="https://example.com",
)


class _FakeResult:
    def __init__(self, rows):
        self._rows = list(rows)

    # chained access used across _strategy_context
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
    """Returns personality rows for PersonalityResult selects, the contact
    stub for `db.get(Account, ...)`, and empty for everything else.
    Dispatch is on the select's entity, so query-order changes in
    _strategy_context don't break this harness.

    KNOWN BLIND SPOTS (documented per the 2026-06-06 postmortem lesson):
    every non-personality SECTION renders its empty branch here — this
    harness can NOT catch regressions in the roles / master-CV /
    achievements / positioning / background / mood / current-role /
    offers rendering. It verifies the personality block + contact lines
    only. Do not extend it casually; a real-DB integration layer is the
    deferred answer (2026-05-29 ADR)."""

    def __init__(self, personality_rows):
        self._personality = personality_rows

    def execute(self, stmt):  # noqa: ANN001
        try:
            entity = stmt.column_descriptions[0]["entity"]
        except (AttributeError, IndexError, KeyError, TypeError):
            entity = None
        if entity is PersonalityResult:
            return _FakeResult(self._personality)
        return _FakeResult([])

    def get(self, model, pk):  # noqa: ANN001
        return _ACCOUNT_STUB


def _row(kind: str, scores: dict) -> SimpleNamespace:
    return SimpleNamespace(
        test_kind=kind, scores=scores, taken_at=datetime.now(UTC)
    )


_BIG5 = {"O": 72, "C": 61, "E": 55, "A": 64, "N": 38}
_FACETS = {
    f"{d}{i}": v
    for d, base in (("O", 70), ("C", 60), ("E", 50), ("A", 60), ("N", 40))
    for i, v in enumerate(
        (base, base + 21, base - 18, base + 5, base - 25, base + 10), start=1
    )
}
_WIP = {"ach": 88, "ind": 92, "rec": 45, "rel": 70, "sup": 30, "wc": 55}
_AGENCY = {"se": 78}


def _context(rows) -> str:
    return _strategy_context(_FakeSession(rows), ACCOUNT_ID)


def test_personality_reading_guide_is_hypothesis_framed() -> None:
    """2026-08 coaching-science remediation: the injected reading guide must
    frame every trait reading as a hypothesis to test with the user, never a
    deterministic prescription — and must cover Neuroticism/Agreeableness
    (never surfaced as topics) and RIASEC (interests signal, not a type)."""
    riasec = {"R": 40, "I": 88, "A": 70, "S": 55, "E": 30, "C": 20}
    ctx = _context([_row("big5", _BIG5), _row("riasec", riasec)])
    # the old deterministic prescription line is gone
    assert "structured, step-by-step advice is preferred" not in ctx
    # hypothesis framing is present
    assert "hypotheses to test" in ctx
    # Neuroticism / Agreeableness reading rule: never surfaced as topics/labels
    assert "never surface" in ctx
    # RIASEC guidance follows the RIASEC data line
    assert "Career interests (RIASEC):" in ctx
    assert "interests signal, not a type" in ctx


def test_wip_and_agency_signals_reach_the_coach() -> None:
    ctx = _context([_row("big5", _BIG5), _row("wip", _WIP), _row("work_agency", _AGENCY)])
    assert "## Personality profile" in ctx
    # wip: top-3 by score (ind 92, ach 88, rel 70), full names, no lowest list
    assert (
        "Work values (O*NET Work Importance Profiler): "
        "top — Independence (92%), Achievement (88%), Relationships (70%)" in ctx
    )
    assert "lowest" not in ctx.split("Work values")[1].split("\n")[0]
    # work_agency line — assert the structural prefix only (the label tail
    # and reading guide are prose, free to be copy-edited; 2026-06-06
    # review: don't couple tests to coaching copy)
    assert "Work self-efficacy (IPIP): 78/100 — high" in ctx
    # the retired constructs never appear
    assert "Schwartz" not in ctx and "Locus of Control" not in ctx
    # contact stub renders — guards the contact block from regressing
    # silently behind a permissive stub (review finding)
    assert "Name: Test User" in ctx and "Email: test@example.com" in ctx


def test_deep_facets_render_and_suppress_work_agency() -> None:
    deep = {**_BIG5, **_FACETS}
    ctx = _context([_row("big5", deep), _row("work_agency", _AGENCY)])
    # facet line present, C1 leads it
    # C1 in the generated fixture = the C-domain base value (60)
    assert "Working-style facets (IPIP-NEO-120): Self-Efficacy 60%" in ctx
    assert "Orderliness" in ctx and "Self-Discipline" in ctx
    assert "Facet reading guide" in ctx
    # postmortem dedup: the standalone work_agency line must NOT render —
    # C1 carries the same construct from the same item pool
    assert "Work self-efficacy (IPIP):" not in ctx


def test_no_personality_rows_means_no_personality_block() -> None:
    ctx = _context([])
    assert "## Personality profile" not in ctx
