"""Behaviour guards for POST /jobs/extract-url.

The handler is thin (rate-limit → delegate to url_fetch → map to response), so
these drive it directly with the service stubbed — the fetch/SSRF logic itself
is covered in tests/services/test_url_fetch.py. What matters here: the rate
limit runs first, and a service `ok=False` is surfaced as a 200 with a reason
(never an error status) so the endpoint can't be used as an SSRF probe oracle.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.jobs import ExtractUrlRequest, extract_url
from app.services import rate_limit, url_fetch


def test_request_schema_bounds() -> None:
    with pytest.raises(ValidationError):
        ExtractUrlRequest(url="")
    with pytest.raises(ValidationError):
        ExtractUrlRequest(url="x" * 2001)
    assert ExtractUrlRequest(url="https://x.test/j").url == "https://x.test/j"


def test_ok_result_maps_to_response(monkeypatch) -> None:
    monkeypatch.setattr(rate_limit, "check", lambda _aid: None)
    monkeypatch.setattr(
        url_fetch,
        "fetch_job_ad",
        lambda _url: url_fetch.FetchResult(
            ok=True, text="JD body", title="Eng", company="Acme", method="json-ld"
        ),
    )
    out = extract_url(ExtractUrlRequest(url="https://x.test/j"), aid=uuid4())
    assert out.ok is True
    assert out.text == "JD body" and out.title == "Eng" and out.method == "json-ld"
    assert out.reason is None


def test_unsupported_source_is_200_with_reason(monkeypatch) -> None:
    monkeypatch.setattr(rate_limit, "check", lambda _aid: None)
    monkeypatch.setattr(
        url_fetch,
        "fetch_job_ad",
        lambda _url: url_fetch.FetchResult(ok=False, reason="unsupported_source"),
    )
    out = extract_url(ExtractUrlRequest(url="https://www.linkedin.com/jobs/1"), aid=uuid4())
    assert out.ok is False and out.reason == "unsupported_source" and out.text == ""


def test_rate_limit_runs_before_fetch(monkeypatch) -> None:
    def _trip(_aid):  # noqa: ANN001, ANN202
        raise HTTPException(status_code=429, detail="slow down")

    monkeypatch.setattr(rate_limit, "check", _trip)
    monkeypatch.setattr(
        url_fetch, "fetch_job_ad", lambda _url: pytest.fail("fetched despite rate limit")
    )
    with pytest.raises(HTTPException) as exc:
        extract_url(ExtractUrlRequest(url="https://x.test/j"), aid=uuid4())
    assert exc.value.status_code == 429
