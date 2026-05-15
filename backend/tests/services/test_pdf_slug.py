"""Tests for app.services.pdf._slug and candidate_filename.

The naming convention powers download filenames recruiters see (e.g.
"Carmelo_Abramo_CV_Acme.pdf"). The slug helper is the load-bearing piece —
it must produce ASCII-only, filesystem-safe output across Latin scripts,
non-Latin scripts, punctuation, and degenerate input. Failures here would
either land users with broken filenames or fall back to "Candidate" silently.
"""

from __future__ import annotations

import pytest

from app.services.pdf import _slug, candidate_filename


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Accents decompose then ASCII-fold. NFKD strips the combining marks.
        ("François Müller", "Francois_Muller"),
        ("José-María", "Jose-Maria"),
        # Non-Latin scripts fall through to empty — caller substitutes
        # "Candidate" / "company". Better than returning gibberish or breaking
        # the filename across mail clients with mixed encoding support.
        ("李小明", ""),
        ("اسم", ""),
        # Punctuation is stripped (apostrophes, etc) but the surrounding letters
        # stay. "O'Brien" → "OBrien" rather than "O_Brien" so the word stays
        # readable in the filename.
        ("O'Brien", "OBrien"),
        # Degenerate inputs.
        ("  --  ", ""),
        ("", ""),
        # Repeated underscores collapse to one.
        ("a___b___c", "a_b_c"),
    ],
)
def test_slug(raw: str, expected: str) -> None:
    assert _slug(raw) == expected


def test_slug_none() -> None:
    assert _slug(None) == ""


def test_candidate_filename_happy_path() -> None:
    assert (
        candidate_filename("Carmelo Abramo", "Acme Corp", "CV", "pdf")
        == "Carmelo_Abramo_CV_Acme_Corp.pdf"
    )


def test_candidate_filename_fallbacks_when_name_missing() -> None:
    # Non-Latin name → falls back to "Candidate".
    assert (
        candidate_filename("李小明", "Acme", "cover_letter", "docx")
        == "Candidate_cover_letter_Acme.docx"
    )


def test_candidate_filename_fallbacks_when_company_missing() -> None:
    assert (
        candidate_filename("Jane Doe", None, "CV", "pdf")
        == "Jane_Doe_CV_company.pdf"
    )


def test_candidate_filename_strips_company_punctuation() -> None:
    # "Acme & Co." has an ampersand and a period that aren't in the
    # [A-Za-z0-9_-] set. Both are stripped; the space between "Acme" and
    # "Co" becomes the underscore.
    assert (
        candidate_filename("Jane Doe", "Acme & Co.", "CV", "pdf")
        == "Jane_Doe_CV_Acme_Co.pdf"
    )


def test_candidate_filename_both_empty() -> None:
    assert (
        candidate_filename(None, None, "CV", "pdf")
        == "Candidate_CV_company.pdf"
    )


def test_candidate_filename_diacritics_end_to_end() -> None:
    """Exercises the NFKD-decompose path through the public API rather than
    via _slug directly. Refactor-resilient: if _slug ever gets inlined or
    renamed, this test stays meaningful because it asserts the contract a
    real caller (the download endpoints) actually depends on."""
    assert (
        candidate_filename("François Müller", "Société Générale", "CV", "pdf")
        == "Francois_Muller_CV_Societe_Generale.pdf"
    )
    assert (
        candidate_filename("José-María", "Açai Co.", "cover_letter", "docx")
        == "Jose-Maria_cover_letter_Acai_Co.docx"
    )
