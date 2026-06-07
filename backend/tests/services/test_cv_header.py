"""Unit tests for the deterministic CV contact header (the supersede fix).

Pure / string-level — no WeasyPrint, no DB (duck-typed account).
"""

from __future__ import annotations

from types import SimpleNamespace

from app.services.cv_header import apply_profile_header, build_contact_header


def _acct(**kw: object) -> SimpleNamespace:
    base = dict(name="", email=None, phone=None, location=None, linkedin_url=None, website=None)
    base.update(kw)
    return SimpleNamespace(**base)


def test_build_header_with_all_fields() -> None:
    h = build_contact_header(
        _acct(name="Jane Doe", email="jane@x.com", phone="+1 555", location="NYC",
              linkedin_url="linkedin.com/in/jane", website="jane.dev")
    )
    assert h is not None
    assert h.startswith("# Jane Doe\n")
    assert "NYC · jane@x.com · +1 555 · linkedin.com/in/jane · jane.dev" in h


def test_build_header_name_only() -> None:
    assert build_contact_header(_acct(name="Jane Doe")) == "# Jane Doe\n"


def test_build_header_none_without_name() -> None:
    assert build_contact_header(_acct(phone="+1 555")) is None


def test_apply_replaces_legacy_header_with_profile() -> None:
    # Simulates a CV whose markdown carried the OLD imported phone.
    md = "# Jane Doe\n\nOld City · jane@x.com · +1 OLD-NUMBER\n\n## Summary\n\nGreat engineer.\n"
    out = apply_profile_header(md, _acct(name="Jane Doe", phone="+1 NEW", location="Berlin"))
    assert out.startswith("# Jane Doe\n\nBerlin · +1 NEW\n")
    assert "+1 OLD-NUMBER" not in out
    assert "## Summary" in out
    assert "Great engineer." in out


def test_apply_prepends_when_no_existing_header() -> None:
    md = "## Summary\n\nGreat engineer.\n"
    out = apply_profile_header(md, _acct(name="Jane Doe", phone="+1 555"))
    assert out.startswith("# Jane Doe\n\n+1 555\n")
    assert "## Summary" in out


def test_apply_noop_without_name() -> None:
    # No profile name → never strip the LLM's header (don't produce a nameless CV).
    md = "# Whatever The LLM Wrote\n\nsome line\n\n## Summary\n"
    assert apply_profile_header(md, _acct()) == md


def test_apply_does_not_eat_a_real_first_paragraph() -> None:
    # Leading H1 followed by a normal sentence (no contact markers) → keep the sentence.
    md = "# Jane Doe\n\nExperienced leader who builds teams.\n\n## Summary\n"
    out = apply_profile_header(md, _acct(name="Jane Doe", location="NYC"))
    assert "Experienced leader who builds teams." in out
    assert out.startswith("# Jane Doe\n\nNYC\n")


def test_apply_does_not_eat_digit_or_plus_summary_line() -> None:
    # Regression: a summary opening with a number / "+" must NOT be mistaken for a
    # contact line. (Bare digits and "+" were over-broad markers.)
    for first in ("10+ years leading enterprise SaaS teams.", "Led 3 launches in 2023."):
        md = f"# Jane Doe\n\n{first}\n\n## Experience\n"
        out = apply_profile_header(md, _acct(name="Jane Doe", location="NYC"))
        assert first in out, f"summary line was wrongly stripped: {first!r}"
        assert out.startswith("# Jane Doe\n\nNYC\n")


def test_apply_strips_email_only_contact_line() -> None:
    # Canonical header always carries the login email, so an email-only contact
    # line under the old name is still recognised and replaced.
    md = "# Jane Doe\n\njane.old@example.com\n\n## Summary\n"
    out = apply_profile_header(md, _acct(name="Jane Doe", email="jane.new@example.com"))
    assert "jane.old@example.com" not in out
    assert "jane.new@example.com" in out
    assert "## Summary" in out


# ---- target-title subtitle (renderer-owned since tailoring v11) ----

def test_build_header_with_target_title_orders_name_title_contact() -> None:
    h = build_contact_header(
        _acct(name="Jane Doe", email="jane@x.com", location="NYC"),
        target_title="AI & Innovation Lead, Operations",
    )
    assert h is not None
    assert h.index("# Jane Doe") < h.index("**AI & Innovation Lead, Operations**")
    assert h.index("**AI & Innovation Lead") < h.index("NYC · jane@x.com")


def test_build_header_without_title_unchanged() -> None:
    with_none = build_contact_header(_acct(name="Jane Doe", email="jane@x.com"), target_title=None)
    legacy = build_contact_header(_acct(name="Jane Doe", email="jane@x.com"))
    assert with_none == legacy
    assert "**" not in with_none


def test_title_markup_is_sanitized() -> None:
    # Emphasis markers / newlines in a hostile or odd title must not break
    # the `**Title**` line the CSS subtitle selector relies on.
    h = build_contact_header(
        _acct(name="Jane Doe"), target_title="Senior *Rockstar*\n## Engineer"
    )
    assert "**Senior Rockstar Engineer**" in h


def test_apply_strips_duplicate_title_heading() -> None:
    # Pre-v11 drafts carry the title as a `##` heading after the contact
    # line — re-applying the header with a target_title must not show it twice.
    md = (
        "# Jane Doe\n\nOld City · jane@x.com\n\n"
        "## AI & Innovation Lead, Operations\n\n## Summary\n\nGreat engineer.\n"
    )
    out = apply_profile_header(
        md, _acct(name="Jane Doe", email="jane@x.com"),
        target_title="AI & Innovation Lead, Operations",
    )
    assert out.count("AI & Innovation Lead, Operations") == 1
    assert "**AI & Innovation Lead, Operations**" in out
    assert "## Summary" in out


def test_apply_keeps_non_matching_heading() -> None:
    # A heading that is NOT the title (e.g. `## Summary`) must never be eaten
    # by the duplicate-title strip.
    md = "# Jane Doe\n\njane@x.com\n\n## Summary\n\nGreat engineer.\n"
    out = apply_profile_header(
        md, _acct(name="Jane Doe", email="jane@x.com"), target_title="Platform Lead"
    )
    assert "## Summary" in out
    assert "Great engineer." in out


# ---- v14 hand-made header shape: contact band after the summary ----

def test_contact_after_summary_places_band_before_first_section() -> None:
    md = (
        "**Strategy | Transformation | Strategic Initiatives**\n\n"
        "Leader with 15 years doing things.\n\n"
        "## Experience\n\n### Acme — Lead\n\n- Did a thing.\n"
    )
    out = apply_profile_header(
        md, _acct(name="Jane Doe", email="jane@x.com", location="NYC"),
        contact_after_summary=True,
    )
    # Order: name, tagline, summary prose, band, Experience.
    assert out.index("# Jane Doe") < out.index("**Strategy | Transformation")
    assert out.index("**Strategy") < out.index("Leader with 15 years")
    assert out.index("Leader with 15 years") < out.index("NYC · jane@x.com")
    assert out.index("NYC · jane@x.com") < out.index("## Experience")
    # The band is fenced by thematic breaks.
    assert "---\n\nNYC · jane@x.com\n\n---" in out


def test_contact_band_fences_are_blank_line_guarded() -> None:
    """A `---` directly under a text line parses as a setext H2 — the
    summary's last line must never become a heading. Every fence needs a
    blank line above it."""
    md = "**Tag**\n\nSummary prose line.\n\n## Experience\n\n- x\n"
    out = apply_profile_header(
        md, _acct(name="Jane Doe", email="jane@x.com"), contact_after_summary=True
    )
    for i, line in enumerate(out.split("\n")):
        if line.strip() == "---":
            assert out.split("\n")[i - 1].strip() == "", (
                f"fence at line {i} not preceded by a blank line"
            )


def test_contact_after_summary_without_headings_appends_band() -> None:
    md = "**Tag**\n\nJust prose, no sections.\n"
    out = apply_profile_header(
        md, _acct(name="Jane Doe", email="jane@x.com"), contact_after_summary=True
    )
    assert out.index("Just prose") < out.index("jane@x.com")


def test_contact_after_summary_strips_disobedient_header_but_keeps_tagline() -> None:
    """The tagline contains '|' (a contact marker) — re-applying the header
    to output that echoes a name H1 must eat the H1, not the tagline."""
    md = (
        "# Jane Doe\n\n"
        "**Strategy | Transformation**\n\n"
        "Prose.\n\n## Experience\n\n- x\n"
    )
    out = apply_profile_header(
        md, _acct(name="Jane Doe", email="jane@x.com"), contact_after_summary=True
    )
    assert out.count("# Jane Doe") == 1
    assert "**Strategy | Transformation**" in out


def test_default_path_unchanged_by_v14_mode() -> None:
    """cv_composer's master-CV path keeps contact under the name."""
    md = "## Summary\n\nGreat engineer.\n"
    out = apply_profile_header(md, _acct(name="Jane Doe", phone="+1 555"))
    assert out.startswith("# Jane Doe\n\n+1 555\n")
    assert "---" not in out
