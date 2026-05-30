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
