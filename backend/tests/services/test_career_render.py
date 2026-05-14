"""Tests for app.services.career_render.

Unit tests on _format_role and _format_date — the pure-function half of the
module. render_career_base_md + sync_career_base_doc are covered indirectly
via the API integration tests once they exist; testing them here would mean
mocking SQLAlchemy session machinery without gaining real coverage.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from app.services.career_render import _format_achievement, _format_date, _format_role


def _role(**overrides) -> SimpleNamespace:
    base = {
        "company": "Acme Corp",
        "title": "Senior Engineer",
        "start_date": date(2022, 3, 1),
        "end_date": date(2024, 8, 1),
        "location": None,
        "employment_type": None,
        "summary": None,
        "achievements": [],
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_format_date_renders_month_year():
    assert _format_date(date(2024, 1, 1)) == "Jan 2024"


def test_format_date_none_means_present():
    assert _format_date(None) == "Present"


def test_format_role_minimal():
    out = _format_role(_role())
    assert out.startswith("## Acme Corp")
    assert "### Senior Engineer" in out
    assert "Mar 2022 – Aug 2024" in out


def test_format_role_current_role_shows_present():
    out = _format_role(_role(end_date=None))
    assert "Mar 2022 – Present" in out


def test_format_role_meta_chain_includes_location_and_type():
    out = _format_role(_role(location="Berlin, DE", employment_type="full-time"))
    assert "Mar 2022 – Aug 2024 · Berlin, DE · full-time" in out


def test_format_role_includes_summary_when_present():
    out = _format_role(_role(summary="Led the platform team through a re-platform."))
    assert "Led the platform team through a re-platform." in out


def test_format_role_renders_achievement_bullets():
    out = _format_role(
        _role(
            achievements=[
                {"text": "Cut p95 latency 60%", "metric": "from 800ms to 320ms"},
                {"text": "Mentored 4 engineers", "metric": None},
            ]
        )
    )
    assert "**Achievements:**" in out
    assert "- Cut p95 latency 60% — _from 800ms to 320ms_" in out
    assert "- Mentored 4 engineers" in out
    assert "_None_" not in out  # null metric must not leak as the literal "None"


def test_format_role_skips_empty_achievement_text():
    out = _format_role(_role(achievements=[{"text": "  ", "metric": "x"}, {"not_a_dict": True}]))
    assert "**Achievements:**" not in out


def test_format_role_handles_no_achievements_key():
    out = _format_role(_role(achievements=None))
    assert "**Achievements:**" not in out


def _achievement(**overrides) -> SimpleNamespace:
    base = {
        "title": "Scaled engineering org from 5 to 30",
        "context": None,
        "metric": None,
        "skills": [],
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_format_achievement_minimal():
    out = _format_achievement(_achievement(), role_label=None)
    assert out == "## Scaled engineering org from 5 to 30"


def test_format_achievement_with_role_label():
    out = _format_achievement(_achievement(), role_label="Acme — VP Engineering")
    assert "## Scaled engineering org from 5 to 30" in out
    assert "_at Acme — VP Engineering_" in out


def test_format_achievement_with_context_and_metric():
    out = _format_achievement(
        _achievement(
            context="Org was 5 engineers, founder-led, no manager layer.",
            metric="Closed 22 hires in 18 months; promoted 3 internally to lead roles.",
        ),
        role_label=None,
    )
    assert "Org was 5 engineers" in out
    assert "**Impact:** Closed 22 hires" in out


def test_format_achievement_with_skills():
    out = _format_achievement(
        _achievement(skills=["hiring", "org design", "performance management"]),
        role_label=None,
    )
    assert "**Skills:** hiring, org design, performance management" in out


def test_format_achievement_no_optional_sections():
    out = _format_achievement(_achievement(), role_label=None)
    assert "**Impact:**" not in out
    assert "**Skills:**" not in out
    assert "_at" not in out
