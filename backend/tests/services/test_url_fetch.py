"""Unit tests for the job-ad URL fetch + extraction service.

No live network: the HTTP path is driven through httpx.MockTransport and DNS is
stubbed via socket.getaddrinfo, so the SSRF guard is exercised against simulated
public/private addresses. The guard trips (deny-list short-circuit, private-IP
block, redirect-to-private, size cap) are the load-bearing cases here — the
happy paths just confirm extraction shape.
"""
from __future__ import annotations

import socket

import httpcore
import httpx
import pytest

from app.config import settings
from app.services import url_fetch

# ── fixtures / helpers ──────────────────────────────────────────────────────

_PUBLIC_IP = "93.184.216.34"  # example.com


def _gai(ip_map: dict[str, str]):
    """Fake getaddrinfo: per-host IP, defaulting to a public address."""

    def _inner(host, *_a, **_k):  # noqa: ANN001
        ip = ip_map.get(host, _PUBLIC_IP)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))]

    return _inner


def _install(monkeypatch, handler, ip_map: dict[str, str] | None = None) -> None:
    """Route every httpx.Client through a MockTransport and stub DNS."""
    real_client = httpx.Client

    def factory(*args, **kwargs):  # noqa: ANN002, ANN003
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(url_fetch.httpx, "Client", factory)
    monkeypatch.setattr(url_fetch.socket, "getaddrinfo", _gai(ip_map or {}))


def _page_handler(html: str, content_type: str = "text/html; charset=utf-8"):
    """Handler that serves `html` for any non-robots path, 404 for robots
    (== robots allows)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, headers={"content-type": content_type}, text=html)

    return handler


_JSONLD_PAGE = """
<html><head>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"JobPosting",
 "title":"Staff Engineer",
 "hiringOrganization":{"@type":"Organization","name":"Acme Corp"},
 "description":"<p>Build <b>great</b> things.</p><ul><li>Python</li><li>SQL</li></ul>"}
</script>
</head><body><div>ignored chrome</div></body></html>
"""

_GRAPH_PAGE = """
<html><head>
<script type="application/ld+json">
{"@context":"https://schema.org","@graph":[
  {"@type":"WebSite","name":"Careers"},
  {"@type":"JobPosting","title":"Data Scientist",
   "hiringOrganization":{"name":"Globex"},
   "description":"Own the model lifecycle end to end."}
]}
</script>
</head><body></body></html>
"""

# Some ATSs (e.g. Uber) entity-escape their JSON-LD: the title carries "&amp;"
# and the description is escaped HTML ("&lt;p&gt;…"). A <script> body is raw
# text to the HTML parser, so these entities reach json.loads intact and must be
# unescaped during extraction.
_ESCAPED_JSONLD_PAGE = (
    '<html><head>'
    '<script type="application/ld+json">'
    '{"@context":"https://schema.org","@type":"JobPosting",'
    ' "title":"Strategy &amp; Operations Lead",'
    ' "hiringOrganization":{"@type":"Organization","name":"Uber &amp; Co"},'
    ' "description":"&lt;p&gt;&lt;strong&gt;About the Role&lt;/strong&gt;&lt;/p&gt;'
    '&lt;ul&gt;&lt;li&gt;Own X &amp; Y&lt;/li&gt;&lt;li&gt;Drive Z&lt;/li&gt;&lt;/ul&gt;"}'
    "</script>"
    "</head><body></body></html>"
)

_READABILITY_PAGE = """
<html><head><style>.x{}</style><script>var a=1;</script></head>
<body><nav>menu</nav>
<main><h1>Backend Engineer</h1><p>We need someone to own our API.</p>
<p>Requirements: 5y Python, Postgres.</p></main>
<footer>copyright</footer></body></html>
"""


# ── early-return branches (no network) ──────────────────────────────────────


def test_disabled_short_circuits(monkeypatch) -> None:
    monkeypatch.setattr(settings, "url_extract_enabled", False)
    # If anything tried to resolve/fetch, these would blow up.
    monkeypatch.setattr(url_fetch.socket, "getaddrinfo", lambda *a, **k: pytest.fail("resolved"))
    r = url_fetch.fetch_job_ad("https://jobs.example.test/x")
    assert r.ok is False and r.reason == "disabled"


@pytest.mark.parametrize("url", ["ftp://x/y", "not a url", "https://", "javascript:alert(1)"])
def test_bad_url(monkeypatch, url: str) -> None:
    monkeypatch.setattr(url_fetch.socket, "getaddrinfo", lambda *a, **k: pytest.fail("resolved"))
    r = url_fetch.fetch_job_ad(url)
    assert r.ok is False and r.reason == "bad_url"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs/view/123",
        "https://uk.indeed.com/viewjob?jk=1",
        "https://glassdoor.com/job/abc",
    ],
)
def test_denylist_short_circuits_without_fetching(monkeypatch, url: str) -> None:
    # A denied source must never reach DNS resolution or a socket.
    monkeypatch.setattr(url_fetch.socket, "getaddrinfo", lambda *a, **k: pytest.fail("resolved"))
    monkeypatch.setattr(url_fetch.httpx, "Client", lambda *a, **k: pytest.fail("opened client"))
    r = url_fetch.fetch_job_ad(url)
    assert r.ok is False and r.reason == "unsupported_source"


# ── SSRF guard ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "192.168.1.10", "169.254.169.254", "::1"])
def test_private_ip_blocked(monkeypatch, ip: str) -> None:
    # The guard runs before any request leaves the client — a handler that
    # fires means a socket would have been opened to the private address.
    def handler(_request: httpx.Request) -> httpx.Response:
        pytest.fail("a request was made to a private address")

    _install(monkeypatch, handler, ip_map={"jobs.example.test": ip})
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/1")
    assert r.ok is False and r.reason == "blocked_private"


def test_redirect_to_private_is_blocked(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.host == "jobs.example.test":
            return httpx.Response(302, headers={"location": "https://internal.example.test/secret"})
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<html></html>")

    _install(monkeypatch, handler, ip_map={"internal.example.test": "10.0.0.9"})
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/1")
    # The first hop resolves public and is fetched; the 302 target resolves
    # private and is rejected before any connection is made to it.
    assert r.ok is False and r.reason == "blocked_private"


def test_redirect_without_location_fails(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302)  # no Location header

    _install(monkeypatch, handler)
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/1")
    assert r.ok is False and r.reason == "fetch_failed"


# ── fetch guards ────────────────────────────────────────────────────────────


def test_non_html_content_type_is_no_content(monkeypatch) -> None:
    _install(monkeypatch, _page_handler("%PDF-1.7", content_type="application/pdf"))
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job.pdf")
    assert r.ok is False and r.reason == "no_content"


def test_oversize_body_is_too_large(monkeypatch) -> None:
    monkeypatch.setattr(settings, "url_extract_max_bytes", 100)
    _install(monkeypatch, _page_handler("<html>" + "x" * 5000 + "</html>"))
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/1")
    assert r.ok is False and r.reason == "too_large"


def test_http_error_status_is_fetch_failed(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(503)

    _install(monkeypatch, handler)
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/1")
    assert r.ok is False and r.reason == "fetch_failed"


def test_robots_disallow_returns_unsupported(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(
                200,
                headers={"content-type": "text/plain"},
                text="User-agent: *\nDisallow: /",
            )
        return httpx.Response(200, headers={"content-type": "text/html"}, text=_JSONLD_PAGE)

    _install(monkeypatch, handler)
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/1")
    assert r.ok is False and r.reason == "unsupported_source"


# ── extraction ──────────────────────────────────────────────────────────────


def test_jsonld_jobposting_extracted(monkeypatch) -> None:
    _install(monkeypatch, _page_handler(_JSONLD_PAGE))
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/1")
    assert r.ok is True and r.method == "json-ld"
    assert r.title == "Staff Engineer"
    assert r.company == "Acme Corp"
    assert "Build great things." in r.text
    assert "Python" in r.text and "SQL" in r.text
    assert "<b>" not in r.text  # description HTML rendered to text


def test_jsonld_escaped_html_description_and_title(monkeypatch) -> None:
    # Regression for the bug where a single parse of escaped-HTML JSON-LD
    # surfaced literal "<p>"/"<strong>" as text and left "&amp;" in the title.
    _install(monkeypatch, _page_handler(_ESCAPED_JSONLD_PAGE))
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/esc")
    assert r.ok is True and r.method == "json-ld"
    # Entities decoded in title/company — a bare "&", never "&amp;".
    assert r.title == "Strategy & Operations Lead"
    assert r.company == "Uber & Co"
    # No tag text and no leftover entities in the rendered body.
    assert "<" not in r.text and ">" not in r.text
    assert "&lt;" not in r.text and "&amp;" not in r.text
    # Content + block structure preserved: heading and both bullets on own lines.
    assert "About the Role" in r.text
    lines = [ln for ln in r.text.splitlines() if ln.strip()]
    assert "Own X & Y" in lines and "Drive Z" in lines


def test_jsonld_graph_wrapper_extracted(monkeypatch) -> None:
    _install(monkeypatch, _page_handler(_GRAPH_PAGE))
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/2")
    assert r.ok is True and r.method == "json-ld"
    assert r.title == "Data Scientist" and r.company == "Globex"
    assert "model lifecycle" in r.text


def test_readability_fallback_when_no_jsonld(monkeypatch) -> None:
    _install(monkeypatch, _page_handler(_READABILITY_PAGE))
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/3")
    assert r.ok is True and r.method == "readability"
    assert "Backend Engineer" in r.text
    assert "own our API" in r.text
    assert "menu" not in r.text and "copyright" not in r.text  # nav/footer stripped


def test_empty_page_is_no_content(monkeypatch) -> None:
    _install(monkeypatch, _page_handler("<html><head></head><body></body></html>"))
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/4")
    assert r.ok is False and r.reason == "no_content"


def test_application_json_jobposting_extracted(monkeypatch) -> None:
    body = (
        '{"@type":"JobPosting","title":"SRE","hiringOrganization":{"name":"Initech"},'
        '"description":"Keep the pagers quiet."}'
    )
    _install(monkeypatch, _page_handler(body, content_type="application/json"))
    r = url_fetch.fetch_job_ad("https://api.example.test/jobs/9")
    assert r.ok is True and r.method == "json-ld"
    assert r.title == "SRE" and r.company == "Initech"


def test_text_capped_and_truncated_flag(monkeypatch) -> None:
    monkeypatch.setattr(url_fetch, "_MAX_TEXT_CHARS", 50)
    long_desc = "word " * 100
    page = (
        '<html><head><script type="application/ld+json">'
        f'{{"@type":"JobPosting","description":"{long_desc.strip()}"}}'
        "</script></head><body></body></html>"
    )
    _install(monkeypatch, _page_handler(page))
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/5")
    assert r.ok is True
    assert len(r.text) == 50 and r.truncated is True


# ── pure helpers ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "host,denied",
    [
        ("linkedin.com", True),
        ("www.linkedin.com", True),
        ("uk.indeed.com", True),
        ("notlinkedin.com", False),
        ("example.com", False),
    ],
)
def test_host_is_denied(host: str, denied: bool) -> None:
    assert url_fetch._host_is_denied(host) is denied


# ── ATS adapters (JSON API) ──────────────────────────────────────────────────


def _route_handler(routes: dict[str, tuple[int, str, str]]):
    """Serve by request path: routes maps path -> (status, body, content_type).
    Unknown paths (incl. robots.txt) 404."""

    def handler(request: httpx.Request) -> httpx.Response:
        spec = routes.get(request.url.path)
        if spec is None:
            return httpx.Response(404)
        status, body, ctype = spec
        return httpx.Response(status, headers={"content-type": ctype}, text=body)

    return handler


def test_workday_adapter_extracts_via_cxs(monkeypatch) -> None:
    api = (
        '{"jobPostingInfo":{"title":"Staff Engineer",'
        '"jobDescription":"&lt;p&gt;Build &amp; ship&lt;/p&gt;'
        '&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;li&gt;SQL&lt;/li&gt;&lt;/ul&gt;",'
        '"location":"Amsterdam"}}'
    )
    routes = {"/wday/cxs/acme/careers/job/Staff-Engineer_R9": (200, api, "application/json")}
    _install(monkeypatch, _route_handler(routes))
    # Leading locale segment + location segment in the public URL must be handled.
    r = url_fetch.fetch_job_ad(
        "https://acme.wd1.myworkdayjobs.com/en-US/careers/job/Amsterdam/Staff-Engineer_R9"
    )
    assert r.ok is True and r.method == "workday"
    assert r.title == "Staff Engineer"
    assert "Build & ship" in r.text  # entity-escaped HTML decoded + tags stripped
    assert "Python" in r.text and "SQL" in r.text
    assert "<" not in r.text and "&lt;" not in r.text


def test_greenhouse_adapter_extracts(monkeypatch) -> None:
    api = (
        '{"title":"Data Engineer","company_name":"Acme",'
        '"content":"&lt;p&gt;Own the pipeline&lt;/p&gt;","location":{"name":"Berlin"}}'
    )
    routes = {"/v1/boards/acme/jobs/4567": (200, api, "application/json")}
    _install(monkeypatch, _route_handler(routes))
    r = url_fetch.fetch_job_ad("https://boards.greenhouse.io/acme/jobs/4567")
    assert r.ok is True and r.method == "greenhouse"
    assert r.title == "Data Engineer" and r.company == "Acme"
    assert "Own the pipeline" in r.text and "<" not in r.text


def test_lever_adapter_extracts(monkeypatch) -> None:
    api = (
        '{"text":"Product Manager","description":"<p>Lead the roadmap</p>",'
        '"lists":[{"text":"Requirements","content":"<ul><li>5y PM</li></ul>"}],'
        '"categories":{"location":"Remote"}}'
    )
    routes = {"/v0/postings/acme/abc-123": (200, api, "application/json")}
    _install(monkeypatch, _route_handler(routes))
    r = url_fetch.fetch_job_ad("https://jobs.lever.co/acme/abc-123")
    assert r.ok is True and r.method == "lever"
    assert r.title == "Product Manager"
    assert "Lead the roadmap" in r.text
    assert "Requirements" in r.text and "5y PM" in r.text


def test_ashby_adapter_extracts(monkeypatch) -> None:
    api = (
        '{"jobs":['
        '{"id":"job-1","title":"Designer","descriptionHtml":"<p>Make it delightful</p>",'
        '"location":"NYC"},'
        '{"id":"job-2","title":"Other Role","descriptionHtml":"<p>nope</p>","location":"LA"}'
        "]}"
    )
    routes = {"/posting-api/job-board/acme": (200, api, "application/json")}
    _install(monkeypatch, _route_handler(routes))
    r = url_fetch.fetch_job_ad("https://jobs.ashbyhq.com/acme/job-1")
    assert r.ok is True and r.method == "ashby"
    assert r.title == "Designer"
    assert "Make it delightful" in r.text
    assert "Other Role" not in r.text and "nope" not in r.text  # matched by id


def test_ats_adapter_falls_through_to_generic(monkeypatch) -> None:
    # Workday host but the CXS API returns garbage → adapter returns None and we
    # fall through to the generic HTML path, which extracts the JSON-LD shell.
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/wday/cxs/"):
            return httpx.Response(
                200, headers={"content-type": "application/json"}, text="not json{"
            )
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, headers={"content-type": "text/html"}, text=_JSONLD_PAGE)

    _install(monkeypatch, handler)
    r = url_fetch.fetch_job_ad("https://acme.wd1.myworkdayjobs.com/careers/job/Eng_R1")
    assert r.ok is True and r.method == "json-ld"  # generic fallback won
    assert r.title == "Staff Engineer"


def test_workday_api_url_derivation() -> None:
    # locale stripped; site = first segment; slug = last segment.
    assert (
        url_fetch._workday_api_url("acme.wd3.myworkdayjobs.com", "/en-US/careers/job/NYC/Eng_R1")
        == "https://acme.wd3.myworkdayjobs.com/wday/cxs/acme/careers/job/Eng_R1"
    )
    # no locale, no location segment.
    assert (
        url_fetch._workday_api_url("philips.wd3.myworkdayjobs.com", "/jobs-and-careers/job/Lead_42")
        == "https://philips.wd3.myworkdayjobs.com/wday/cxs/philips/jobs-and-careers/job/Lead_42"
    )


# ── resource limits (pre-launch audit, 2026-11-13) ──────────────────────────


@pytest.mark.parametrize(
    "ip",
    ["100.64.0.1", "100.127.255.254", "::ffff:10.0.0.1", "::ffff:127.0.0.1", "192.0.0.8"],
)
def test_non_global_ranges_are_not_public(ip: str) -> None:
    """100.64.0.0/10 (carrier-grade NAT) is neither `is_private` nor
    `is_reserved`; IPv4-mapped IPv6 must be judged as the IPv4 it reaches."""
    import ipaddress

    assert url_fetch._is_public(ipaddress.ip_address(ip)) is False


def test_public_address_is_public() -> None:
    import ipaddress

    assert url_fetch._is_public(ipaddress.ip_address("93.184.216.34")) is True
    assert url_fetch._is_public(ipaddress.ip_address("2606:4700:4700::1111")) is True


def test_oversized_robots_is_ignored_not_buffered(monkeypatch) -> None:
    """An endless robots.txt used to be read whole into memory. Now it is
    cut at the cap and treated like a missing file."""
    huge = "User-agent: *\nDisallow: /\n" + ("# padding\n" * 60_000)
    assert len(huge) > url_fetch._ROBOTS_MAX_BYTES

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, headers={"content-type": "text/plain"}, text=huge)
        return httpx.Response(200, headers={"content-type": "text/html"}, text=_JSONLD_PAGE)

    _install(monkeypatch, handler)
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/1")
    assert r.ok is True


def test_total_deadline_aborts_the_fetch(monkeypatch) -> None:
    """Past the wall-clock budget the fetch fails instead of holding a
    worker thread for as long as the remote keeps trickling bytes."""
    _install(monkeypatch, _page_handler(_JSONLD_PAGE))
    monkeypatch.setattr(url_fetch, "_TOTAL_DEADLINE_SECONDS", -1.0)
    r = url_fetch.fetch_job_ad("https://jobs.example.test/job/1")
    assert r.ok is False and r.reason == "fetch_failed"


# ── DNS rebinding (security review 2026-12-11, M1) ──────────────────────────


def test_pinned_backend_connects_to_the_address_it_checked(monkeypatch) -> None:
    monkeypatch.setattr(url_fetch.socket, "getaddrinfo", _gai({"jobs.example.test": _PUBLIC_IP}))
    seen: list[tuple[str, int]] = []

    def fake_connect(self, host, port, **kwargs):  # noqa: ANN001, ANN003
        seen.append((host, port))
        return "stream"

    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", fake_connect)
    assert url_fetch._PinnedBackend().connect_tcp("jobs.example.test", 443) == "stream"
    assert seen == [(_PUBLIC_IP, 443)]


def test_pinned_backend_refuses_a_rebound_private_answer(monkeypatch) -> None:
    """The name resolved public for the first check; at connect time it
    answers 10.0.0.5. The socket must never open."""
    answers = iter(["93.184.216.34", "10.0.0.5"])

    def rebinding(host, *a, **k):  # noqa: ANN001, ANN002, ANN003
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(answers), 0))]

    monkeypatch.setattr(url_fetch.socket, "getaddrinfo", rebinding)
    monkeypatch.setattr(
        httpcore.SyncBackend, "connect_tcp", lambda *a, **k: pytest.fail("connected")
    )
    url_fetch._assert_public_host("rebind.example.test")
    with pytest.raises(url_fetch._Blocked) as e:
        url_fetch._PinnedBackend().connect_tcp("rebind.example.test", 443)
    assert e.value.reason == "blocked_private"


def test_fetch_uses_the_pinned_backend() -> None:
    transport = url_fetch._pinned_transport()
    assert isinstance(transport._pool._network_backend, url_fetch._PinnedBackend)
