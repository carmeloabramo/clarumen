"""Tests for app.schemas.assessment schema slack (Task 0.9, prompt audit P0).

Two findings from the prompt audit:

1. `recommended_cv_slot` was a required `CVSlot` literal, but the
   assessor prompt tells the model "never select an empty slot" — for a
   new user with zero composed CVs, there is no slot to pick, so the
   schema demanded something the prompt forbids. `recommended_cv_slot`
   is now `CVSlot | None`, and `render_markdown` shows "none available"
   for the None case.
2. `render_markdown` silently dropped `Evidence.quote` even though the
   assessor prompt works to produce verbatim quotes. The matches loop
   now emits a `> "..."` line above the talking point when a quote is
   present, and omits it when the quote is empty.

Pure pydantic/pure-function tests — no DB, no Anthropic, no TestClient,
matching the monkeypatch-free style already used for other schema-only
modules in this suite.
"""

from __future__ import annotations

import pytest

from app.schemas.assessment import (
    Assessment,
    Evidence,
    Match,
    Overall,
    ValidationError,
    render_markdown,
)


def _overall(**overrides) -> Overall:
    base = dict(
        fit_score=8,
        tier="A",
        recommended_cv_slot="slot_1",
        apply_recommendation="apply",
        rationale="Strong technical match.",
    )
    base.update(overrides)
    return Overall(**base)


def _assessment(overall: Overall, **overrides) -> Assessment:
    base = dict(
        overall=overall,
        matches=[],
        gaps=[],
        hidden_signals=[],
        energy_alignment="medium",
    )
    base.update(overrides)
    return Assessment(**base)


class TestRecommendedCvSlotOptional:
    def test_none_slot_validates(self) -> None:
        overall = _overall(recommended_cv_slot=None)
        assert overall.recommended_cv_slot is None

    def test_missing_slot_defaults_to_none(self) -> None:
        """The field has a default now, so a model response that omits it
        entirely (rather than emitting null) must still validate."""
        payload = dict(
            fit_score=5,
            tier="B",
            apply_recommendation="stretch",
            rationale="Partial match.",
        )
        overall = Overall(**payload)
        assert overall.recommended_cv_slot is None

    def test_valid_slot_still_validates(self) -> None:
        overall = _overall(recommended_cv_slot="slot_2")
        assert overall.recommended_cv_slot == "slot_2"

    def test_invalid_slot_value_still_rejected(self) -> None:
        """Not-a-real-slot strings must still fail — only None became
        legal, the literal enum itself didn't loosen."""
        with pytest.raises(ValidationError):
            _overall(recommended_cv_slot="slot_99")


class TestRenderMarkdownSlot:
    def test_none_slot_renders_none_available(self) -> None:
        assessment = _assessment(_overall(recommended_cv_slot=None))
        md = render_markdown(assessment)
        assert "**CV slot:** none available" in md

    def test_populated_slot_renders_slot_value(self) -> None:
        assessment = _assessment(_overall(recommended_cv_slot="slot_3"))
        md = render_markdown(assessment)
        assert "**CV slot:** slot_3" in md


class TestRenderMarkdownQuote:
    def test_quote_present_renders_quote_line_before_talking_point(self) -> None:
        match = Match(
            requirement="5+ years Python",
            strength="strong",
            evidence=[
                Evidence(
                    source="career_base",
                    quote="Led a team of 8 engineers building a Python platform.",
                    talking_point="Direct match on Python leadership experience.",
                )
            ],
        )
        assessment = _assessment(_overall(), matches=[match])
        md = render_markdown(assessment)

        quote_line = '  - > "Led a team of 8 engineers building a Python platform."'
        talking_point_line = (
            "  - Direct match on Python leadership experience.  *(source: career_base)*"
        )
        assert quote_line in md
        assert talking_point_line in md

        lines = md.splitlines()
        assert lines.index(quote_line) < lines.index(talking_point_line), (
            "quote line must appear before its talking-point line"
        )

    def test_empty_quote_renders_no_quote_line(self) -> None:
        match = Match(
            requirement="Stakeholder management",
            strength="moderate",
            evidence=[
                Evidence(
                    source="master_cv_slot_1",
                    quote="",
                    talking_point="Some adjacent experience.",
                )
            ],
        )
        assessment = _assessment(_overall(), matches=[match])
        md = render_markdown(assessment)

        assert '> "' not in md
        assert "  - Some adjacent experience.  *(source: master_cv_slot_1)*" in md
