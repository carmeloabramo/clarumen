"""Unit tests for the cv_composer agent's prompt assembly.

The LLM call itself is not exercised — these tests cover the pure function
`_format_user_prompt` which translates the saved configuration into the
markdown the LLM sees. Verifies role ordering, achievement subset selection,
target-audience presence, and the empty-input fallbacks.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

from app.agents.cv_composer import _format_user_prompt


def _role(**overrides) -> SimpleNamespace:
    base = {
        "id": uuid4(),
        "company": "Acme Corp",
        "title": "Senior Engineer",
        "summary": "Led the platform team.",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _ach(**overrides) -> SimpleNamespace:
    base = {
        "id": uuid4(),
        "title": "Cut p95 latency 60%",
        "metric": "from 800ms to 320ms",
        "context": None,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_prompt_includes_target_audience():
    out = _format_user_prompt(
        target_audience="VP of Eng at series-B fintech",
        positioning="20 years scaling platform teams.",
        selected_roles=[],
        achievements_by_role={},
    )
    assert "**Target audience:** VP of Eng at series-B fintech" in out


def test_prompt_falls_back_when_no_target_audience():
    out = _format_user_prompt(
        target_audience=None,
        positioning="Some positioning.",
        selected_roles=[],
        achievements_by_role={},
    )
    assert "(none specified" in out


def test_prompt_falls_back_when_no_positioning():
    out = _format_user_prompt(
        target_audience="Director of Engineering",
        positioning="",
        selected_roles=[],
        achievements_by_role={},
    )
    assert "(no positioning provided" in out


def test_prompt_preserves_role_order():
    r1 = _role(company="First Corp", title="VP Eng")
    r2 = _role(company="Second Corp", title="Director")
    r3 = _role(company="Third Corp", title="Manager")
    out = _format_user_prompt(
        target_audience=None,
        positioning="",
        selected_roles=[r1, r2, r3],
        achievements_by_role={},
    )
    # The roles must appear in the order passed in — order in role_ids is
    # the display order in the composed CV.
    idx1 = out.index("VP Eng at First Corp")
    idx2 = out.index("Director at Second Corp")
    idx3 = out.index("Manager at Third Corp")
    assert idx1 < idx2 < idx3


def test_prompt_emits_achievement_subset_per_role():
    r1 = _role(company="Acme", title="Senior Engineer")
    r2 = _role(company="Beta Co", title="Staff Engineer")
    a_for_r1 = _ach(title="Led migration", metric="40 services")
    a_for_r2 = _ach(title="Reduced incident rate", metric="from 5/wk to 1/wk")
    out = _format_user_prompt(
        target_audience=None,
        positioning="",
        selected_roles=[r1, r2],
        achievements_by_role={r1.id: [a_for_r1], r2.id: [a_for_r2]},
    )
    # Each role's achievements appear under that role's header
    r1_block = out[out.index("Senior Engineer at Acme") : out.index("Staff Engineer at Beta Co")]
    r2_block = out[out.index("Staff Engineer at Beta Co") :]
    assert "Led migration" in r1_block
    assert "40 services" in r1_block
    assert "Led migration" not in r2_block  # not assigned to r2
    assert "Reduced incident rate" in r2_block
    assert "from 5/wk to 1/wk" in r2_block


def test_prompt_omits_achievement_section_when_role_has_none():
    r1 = _role()
    out = _format_user_prompt(
        target_audience=None,
        positioning="",
        selected_roles=[r1],
        achievements_by_role={},
    )
    assert "Selected achievements for this role:" not in out


def test_prompt_includes_achievement_context_when_present():
    r1 = _role()
    a = _ach(context="Org was 5 engineers, founder-led, no manager layer.")
    out = _format_user_prompt(
        target_audience=None,
        positioning="",
        selected_roles=[r1],
        achievements_by_role={r1.id: [a]},
    )
    assert "Org was 5 engineers" in out


def test_prompt_no_roles_emits_summary_fallback():
    out = _format_user_prompt(
        target_audience="Anything",
        positioning="Some positioning",
        selected_roles=[],
        achievements_by_role={},
    )
    assert "compose a one-page summary CV" in out


def test_prompt_emits_no_metric_segment_when_metric_is_none():
    """Honesty guard at the input layer: a metric-less achievement must reach
    the LLM with no fabricated number. The composer only appends the `— _..._`
    metric segment when a.metric is truthy, so a null metric leaves the bullet
    as a bare title — the deliberate gap stays a gap."""
    r1 = _role()
    a = _ach(title="Stood up the first on-call rotation", metric=None)
    out = _format_user_prompt(
        target_audience=None,
        positioning="",
        selected_roles=[r1],
        achievements_by_role={r1.id: [a]},
    )
    assert "Stood up the first on-call rotation" in out
    # No metric italics segment, and nothing invented after the title.
    assert "_None_" not in out
    assert "- Stood up the first on-call rotation\n" in out + "\n"


def test_prompt_emits_metric_segment_only_when_present():
    r1 = _role()
    a = _ach(title="Grew conversion", metric="18%")
    out = _format_user_prompt(
        target_audience=None,
        positioning="",
        selected_roles=[r1],
        achievements_by_role={r1.id: [a]},
    )
    assert "- Grew conversion — _18%_" in out
