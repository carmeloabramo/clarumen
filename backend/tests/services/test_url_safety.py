"""Stored URLs that become `<a href>` must not carry a script scheme."""
from __future__ import annotations

import pytest

from app.api.feedback import FeedbackIn
from app.api.jobs import JobCreate
from app.services.url_safety import safe_http_url, safe_link_or_path

_HOSTILE = [
    "javascript:alert(1)",
    "JaVaScRiPt:fetch('https://evil.example')",
    " javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    "file:///etc/passwd",
    "//evil.example/path",
    "https://ok.example/\" onclick=\"x",
    "https://ok.example/ <script>",
]


@pytest.mark.parametrize("value", _HOSTILE)
def test_hostile_values_are_dropped(value: str) -> None:
    assert safe_http_url(value) == ""
    assert safe_link_or_path(value) is None


def test_http_urls_pass_through() -> None:
    url = "https://jobs.example.com/role/123?ref=a&b=c#apply"
    assert safe_http_url(url) == url
    assert safe_link_or_path(url) == url
    assert safe_http_url("http://example.com") == "http://example.com"


def test_bare_host_is_upgraded_for_job_links() -> None:
    assert safe_http_url("linkedin.com/jobs/view/1") == "https://linkedin.com/jobs/view/1"
    assert safe_http_url("  example.com  ") == "https://example.com"


def test_same_site_path_is_kept_for_feedback() -> None:
    assert safe_link_or_path("/jobs/abc?tab=cv") == "/jobs/abc?tab=cv"
    assert safe_link_or_path("") is None
    assert safe_link_or_path(None) is None


def test_feedback_model_strips_script_urls() -> None:
    body = FeedbackIn(kind="bug", text="x", url="javascript:alert(document.cookie)")
    assert body.url is None
    assert FeedbackIn(kind="bug", text="x", url="/board").url == "/board"


def test_job_create_normalises_source_url() -> None:
    raw = "A job description long enough."
    assert JobCreate(source_url="javascript:alert(1)", raw_text=raw).source_url == ""
    assert JobCreate(source_url="", raw_text=raw).source_url == ""
    assert (
        JobCreate(source_url="https://example.com/j/1", raw_text=raw).source_url
        == "https://example.com/j/1"
    )
