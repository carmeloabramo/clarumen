"""Guards for the cover-letter chrome (letterhead + sign-off).

The chrome interpolates profile and job-record strings into HTML at render
time — company names and JD-derived fields are user/pasted data, so escaping
is load-bearing. Everything here runs without WeasyPrint: the builders are
pure string functions, validation precedes the lazy native import.
"""

from __future__ import annotations

from app.services.pdf import (
    letter_chrome_html,
    letter_chrome_markdown,
    letter_salutation,
    letter_signoff,
)


def test_letterhead_escapes_hostile_fields() -> None:
    out = letter_chrome_html(
        "<p>body</p>",
        name='Eve <script>alert("x")</script>',
        contact_bits=["a@b.c", "<img src=x>"],
        company="Acme <b>Corp</b>",
        job_title="CTO & Founder",
        job_location="Milan",
        signoff="Best regards,",
    )
    assert "<script>" not in out
    assert "<img" not in out
    assert "<b>Corp</b>" not in out
    assert "&lt;script&gt;" in out
    assert "CTO &amp; Founder" in out


def test_letterhead_full_structure() -> None:
    out = letter_chrome_html(
        "<p>body</p>",
        name="Carmelo Abramo",
        contact_bits=["Milan", "c@x.io"],
        company="Adyen",
        job_title="AI Director",
        job_location="Amsterdam",
        signoff="Best regards,",
    )
    assert "<h1>Carmelo Abramo</h1>" in out
    assert '<p class="contact">Milan · c@x.io</p>' in out
    assert "<p>Adyen — AI Director</p>" in out
    assert "<p>Amsterdam</p>" in out
    assert '<section class="body">' in out
    assert '<p class="signoff">Best regards,<br>Carmelo Abramo</p>' in out


def test_letterhead_degrades_field_by_field() -> None:
    # No chrome data at all: body only, no empty header/footer elements.
    bare = letter_chrome_html("<p>body</p>")
    assert "<header>" not in bare
    assert "signoff" not in bare
    assert "<p>body</p>" in bare
    # Empty contact list (cv_header.contact_bits on a blank profile) is
    # indistinguishable from None: no empty <p class="contact"> emitted.
    no_contact = letter_chrome_html("<p>b</p>", name="N", contact_bits=[])
    assert "contact" not in no_contact
    # Sign-off requires a name to sign with.
    unsigned = letter_chrome_html("<p>b</p>", signoff="Best regards,")
    assert "signoff" not in unsigned
    # Job ref renders location-only when company/title are absent.
    loc_only = letter_chrome_html("<p>b</p>", name="N", job_location="Milan")
    assert '<div class="ref">' in loc_only
    assert "<p>Milan</p>" in loc_only
    assert " — " not in loc_only
    # Ref without any name/contact renders bare — no <header> wrapper, so
    # the templates' ruled letterhead block never draws empty.
    ref_only = letter_chrome_html("<p>b</p>", company="Acme", job_title="CTO")
    assert "<header>" not in ref_only
    assert '<div class="ref">' in ref_only


def test_salutation_precedes_body() -> None:
    out = letter_chrome_html(
        "<p>body</p>",
        name="Carmelo Abramo",
        contact_bits=["Milan", "c@x.io"],
        company="Adyen",
        job_title="AI Director",
        salutation="Dear Hiring Manager,",
        signoff="Best regards,",
    )
    assert '<p class="salutation">Dear Hiring Manager,</p>' in out
    # Greeting sits below the letterhead but above the body section.
    assert out.index("<h1>") < out.index('class="salutation"')
    assert out.index('class="salutation"') < out.index('<section class="body">')


def test_salutation_degrades_by_omission() -> None:
    # No salutation passed: no empty greeting element emitted.
    none = letter_chrome_html("<p>b</p>", name="N", signoff="Best regards,")
    assert "salutation" not in none


def test_docx_chrome_markdown_shape() -> None:
    out = letter_chrome_markdown(
        "Body.",
        name="Carmelo Abramo",
        contact_bits=["Milan", "c@x.io"],
        company="Adyen",
        job_title="AI Director",
        job_location="Amsterdam",
        salutation="Gentile Responsabile delle Assunzioni,",
        signoff="Cordiali saluti,",
    )
    assert out.startswith("# Carmelo Abramo\n")
    assert "Milan · c@x.io" in out
    assert "*Adyen — AI Director — Amsterdam*" in out
    # Salutation sits between the job ref and the body, above the sign-off.
    assert out.index("*Adyen") < out.index("Gentile Responsabile")
    assert out.index("Gentile Responsabile") < out.index("Body.")
    assert out.rstrip().endswith("Cordiali saluti,\\\nCarmelo Abramo")


def test_salutation_localization_and_fallback() -> None:
    assert letter_salutation("it") == "Gentile Responsabile delle Assunzioni,"
    assert letter_salutation("fr") == "Madame, Monsieur,"
    assert letter_salutation("EN") == "Dear Hiring Manager,"
    # Unknown / missing language degrades to English, never raises.
    assert letter_salutation("xx") == "Dear Hiring Manager,"
    assert letter_salutation(None) == "Dear Hiring Manager,"


def test_signoff_localization_and_fallback() -> None:
    assert letter_signoff("it") == "Cordiali saluti,"
    assert letter_signoff("de") == "Mit freundlichen Grüßen,"
    assert letter_signoff("EN") == "Best regards,"
    # Unknown / missing language degrades to English, never raises.
    assert letter_signoff("xx") == "Best regards,"
    assert letter_signoff(None) == "Best regards,"
