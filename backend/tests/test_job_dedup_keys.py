"""posting_key: the same posting under different links gets one key."""

from __future__ import annotations

import pytest

from app.services.job_dedup import _fold, posting_key


@pytest.mark.parametrize(
    ("a", "b"),
    [
        (
            "https://job-boards.greenhouse.io/adyen/jobs/8360175?gh_src=ynq8puf91us",
            "https://boards.greenhouse.io/adyen/jobs/8360175",
        ),
        ("https://boards.greenhouse.io/adyen/jobs/8113927", "https://careers.adyen.com/x?gh_jid=8113927"),
        ("https://jobs.lever.co/acme/ABC-123?lever-source=x", "https://jobs.lever.co/acme/abc-123/apply"),
        ("https://jobs.ashbyhq.com/remote/7799283003", "jobs.ashbyhq.com/remote/7799283003"),
        (
            "https://www.linkedin.com/jobs/view/senior-manager-at-x-4012345678/?trk=a",
            "https://www.linkedin.com/jobs/search/?currentJobId=4012345678",
        ),
        ("https://nl.indeed.com/viewjob?jk=abc123&from=x", "https://www.indeed.com/viewjob?jk=ABC123"),
        ("https://acme.wd3.myworkdayjobs.com/en-US/careers/job/Amsterdam/Lead_R-1234",
         "https://acme.wd3.myworkdayjobs.com/careers/job/x/Lead_R-1234"),
        ("https://www.example.com/careers/lead/?utm_source=x#top", "https://example.com/careers/lead"),
    ],
)
def test_same_posting_same_key(a: str, b: str) -> None:
    assert posting_key(a) == posting_key(b) is not None


def test_different_postings_differ() -> None:
    assert posting_key("https://boards.greenhouse.io/a/jobs/1") != posting_key(
        "https://boards.greenhouse.io/a/jobs/2"
    )
    assert posting_key("https://example.com/jobs/1") != posting_key("https://example.com/jobs/2")


def test_no_link_no_key() -> None:
    assert posting_key("") is None and posting_key(None) is None


def test_fold_ignores_case_and_punctuation() -> None:
    assert _fold("Sr. S&O Manager – Revenue") == _fold("sr s o manager revenue")
