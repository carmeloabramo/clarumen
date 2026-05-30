"""Unit tests for the education/credential CV-context formatters. Pure."""

from __future__ import annotations

from datetime import date

from app.agents import (
    _date_span,
    _format_credentials,
    _format_education,
    _format_patents,
    _format_publications,
    _format_volunteering,
)


class _Row:
    def __init__(self, **kw: object) -> None:
        self.__dict__.update(kw)


def test_date_span() -> None:
    assert _date_span(None, None) == ""
    assert _date_span(date(2018, 9, 1), None) == "2018-09-01 – present"
    assert _date_span(date(2018, 9, 1), date(2021, 6, 1)) == "2018-09-01 – 2021-06-01"


def test_format_education_includes_degree_field_institution_and_skips_empty() -> None:
    rows = [
        _Row(
            degree="BSc",
            field_of_study="Computer Science",
            institution="MIT",
            start_date=date(2015, 9, 1),
            end_date=date(2019, 6, 1),
            location="Cambridge, US",
            notes="Thesis on distributed systems",
        ),
        _Row(
            degree=None, field_of_study=None, institution="Open University",
            start_date=None, end_date=None, location=None, notes=None,
        ),
    ]
    out = _format_education(rows)
    assert "- BSc in Computer Science, MIT (2015-09-01 – 2019-06-01) — Cambridge, US" in out
    assert "  Thesis on distributed systems" in out
    # Sparse row falls back to "Studies" and carries no trailing noise.
    assert "- Studies, Open University" in out


def test_format_education_appends_grade_inline_when_present() -> None:
    rows = [
        _Row(
            degree="BSc", field_of_study="CS", institution="MIT",
            start_date=date(2015, 9, 1), end_date=date(2019, 6, 1),
            location="Cambridge, US", grade="3.9/4.0", notes=None,
        ),
        _Row(
            degree="MSc", field_of_study=None, institution="ETH",
            start_date=None, end_date=None, location=None, grade=None, notes=None,
        ),
    ]
    out = _format_education(rows)
    assert "— 3.9/4.0" in out  # grade appended to the entry head
    # The grade-less row carries no trailing dangling separator.
    assert "MSc, ETH" in out
    assert out.count("3.9/4.0") == 1


def test_format_volunteering_role_org_dates_and_description() -> None:
    rows = [
        _Row(
            organization="Red Cross", role="Coordinator",
            start_date=date(2021, 1, 1), end_date=None,
            location="Berlin", description="Ran the weekend shelter rota.",
        ),
        _Row(
            organization="Local Library", role=None,
            start_date=None, end_date=None, location=None, description=None,
        ),
    ]
    out = _format_volunteering(rows)
    assert "- Coordinator, Red Cross (2021-01-01 – present) — Berlin" in out
    assert "  Ran the weekend shelter rota." in out
    assert "- Local Library" in out


def test_format_publications_title_authors_venue_year() -> None:
    rows = [
        _Row(title="Privacy-Preserving ML", authors="Doe, J.; Smith, A.",
             venue="NeurIPS", year=2023, url="arxiv.org/abs/1"),
        _Row(title="Untitled Draft", authors=None, venue=None, year=None, url=None),
    ]
    out = _format_publications(rows)
    assert "- Privacy-Preserving ML — Doe, J.; Smith, A. (NeurIPS, 2023) [arxiv.org/abs/1]" in out
    assert "- Untitled Draft" in out


def test_format_patents_number_status_date() -> None:
    rows = [
        _Row(title="Distributed Cache", patent_number="US123456", status="granted",
             grant_date=date(2022, 5, 1), filing_date=date(2020, 1, 1)),
        _Row(title="Pending Idea", patent_number=None, status="pending",
             grant_date=None, filing_date=None),
    ]
    out = _format_patents(rows)
    assert "- Distributed Cache (US123456) — granted (2022-05-01)" in out
    assert "- Pending Idea — pending" in out


def test_format_credentials_groups_name_issuer_date_and_extras() -> None:
    rows = [
        _Row(
            name="AWS Solutions Architect", issuer="Amazon", issue_date=date(2022, 3, 1),
            credential_id="ABC-123", url="aws.amazon.com/verify",
        ),
        _Row(name="Intro to ML", issuer=None, issue_date=None, credential_id=None, url=None),
    ]
    out = _format_credentials(rows)
    expected = (
        "- AWS Solutions Architect — Amazon (2022-03-01) "
        "[ID: ABC-123, aws.amazon.com/verify]"
    )
    assert expected in out
    assert "- Intro to ML" in out
