"""Server-side job-ad URL fetch + extraction.

Given a job-posting URL the user pastes, fetch the page and pull out the job
description text so the frontend can prefill the paste box (the user still
reviews + submits — see POST /jobs/extract-url).

Scope is deliberate (per the 2026-06-17 ADR in docs/13-decisions.md):

* We fetch *public* career-site / ATS pages that publish `schema.org/JobPosting`
  JSON-LD — data those sites emit specifically so Google for Jobs can index it.
* LinkedIn / Indeed / Glassdoor are deny-listed: their ToS forbid automated
  access (LinkedIn §8.2 names scrapers *and* browser add-ons). The only
  ToS-clean path there is the user copy/pasting, so we short-circuit to a
  "paste instead" hint without ever opening a socket.

Because the endpoint fetches a URL the *user* supplies, this is an SSRF surface.
The guards below (scheme allow-list, deny-list, resolve-and-reject-private-IPs
re-checked on every redirect hop, byte cap, timeout) bound the blast radius.
DNS rebinding (a host that resolves public for our check and private when
httpx connects) is closed by `_PinnedBackend`: the socket connects to the very
address that passed the check, while TLS SNI and the Host header keep the
name. That mattered once MCP's add_job stored the fetched body where get_job
returns it (security review 2026-12-11, M1). This module is pure (no DB) so
it unit-tests against httpx.MockTransport.
"""
from __future__ import annotations

import html
import ipaddress
import json
import logging
import re
import socket
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpcore
import httpx
from selectolax.parser import HTMLParser

from app.config import settings

log = logging.getLogger(__name__)

# Mirrors api/jobs.py::_MAX_PASTED_JD_CHARS. Defined locally rather than
# imported because services must not depend on the api layer (layering rule,
# docs/10-conventions.md). Keep the two in lock-step.
_MAX_TEXT_CHARS = 50_000
_MAX_REDIRECTS = 3
# Wall-clock budget for one extraction, robots.txt and redirects included.
# httpx's `read` timeout restarts on every chunk, so without this a server
# that trickles one byte every few seconds held a worker thread for hours —
# enough such requests and every `def` endpoint stops answering.
_TOTAL_DEADLINE_SECONDS = 20.0
# robots.txt is read through the same capped reader as the page. It used to
# be `client.get()`, which buffers the whole body: an endless robots.txt was
# an out-of-memory kill. Anything past this size is not a real robots file.
_ROBOTS_MAX_BYTES = 200 * 1024
# Content types we know how to extract from. Anything else (PDF, image, binary)
# is treated as no usable content rather than fed to the parser.
_HTML_TYPES = {"text/html", "application/xhtml+xml"}
_JSON_TYPES = {"application/json", "application/ld+json"}


@dataclass
class FetchResult:
    """Outcome of a fetch+extract. `ok=False` carries a machine-readable
    `reason` the frontend maps to a hint; it never carries an internal error
    string (those are logged, not returned)."""

    ok: bool
    text: str = ""
    title: str | None = None
    company: str | None = None
    method: str | None = None  # "json-ld"|"readability"|"workday"|"greenhouse"|"lever"|"ashby"
    reason: str | None = None  # "disabled"|"bad_url"|"unsupported_source"|...
    truncated: bool = False


class _Blocked(Exception):
    """Internal control-flow signal: a guard tripped. Carries the reason code
    surfaced to the caller. Never propagates out of fetch_job_ad."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# ── public entry ────────────────────────────────────────────────────────────


def fetch_job_ad(url: str) -> FetchResult:
    if not settings.url_extract_enabled:
        return FetchResult(ok=False, reason="disabled")

    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return FetchResult(ok=False, reason="bad_url")
    if _host_is_denied(parsed.hostname):
        return FetchResult(ok=False, reason="unsupported_source")

    # Known JS-rendered / API-first ATSs (Workday, Greenhouse, Lever, Ashby):
    # route to their JSON API. Returns None on no-match OR any adapter failure,
    # so we always fall through to the generic HTML path below — adapters only
    # ever add reach, never regress a site that also server-renders.
    adapted = _try_ats(parsed)
    if adapted is not None:
        return adapted

    try:
        body, content_type = _fetch(url)
    except _Blocked as e:
        return FetchResult(ok=False, reason=e.reason)
    except Exception:  # noqa: BLE001 — never leak fetch internals to the user
        log.warning("url_fetch failed for host=%s", parsed.hostname, exc_info=True)
        return FetchResult(ok=False, reason="fetch_failed")

    return _extract(body, content_type)


# ── deny-list + SSRF guard ──────────────────────────────────────────────────


def _host_is_denied(host: str) -> bool:
    host = host.lower().rstrip(".")
    for dom in settings.url_extract_deny_domains:
        dom = dom.lower().strip()
        if dom and (host == dom or host.endswith("." + dom)):
            return True
    return False


def _is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    # An IPv4-mapped IPv6 address (::ffff:10.0.0.1) is judged as the IPv4
    # address it reaches.
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    # `is_global` is the allow-list form of the question and catches ranges
    # the explicit checks below miss — notably 100.64.0.0/10 (carrier-grade
    # NAT, used for internal networking by several cloud providers), which is
    # neither `is_private` nor `is_reserved`. The explicit checks stay as a
    # second, readable layer.
    return ip.is_global and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local  # incl. 169.254.169.254 cloud metadata + fe80::/10
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def _assert_public_host(host: str) -> str:
    """Resolve `host` and raise _Blocked unless every address is public.
    Rejecting on *any* private result closes the dual-A-record trick (one
    public, one private) — we never connect if a private address is in play.
    Returns the first address, which is the one to connect to."""
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise _Blocked("fetch_failed") from e
    if not infos:
        raise _Blocked("fetch_failed")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not _is_public(ip):
            raise _Blocked("blocked_private")
    return str(infos[0][4][0])


class _PinnedBackend(httpcore.SyncBackend):
    """Resolves and checks the host at connect time, then connects to that
    checked address. httpcore does TLS afterwards with the URL's host name, so
    SNI and certificate checks are unchanged. Without this, httpx resolved the
    name a second time and a rebinding DNS server could answer private."""

    def connect_tcp(  # type: ignore[override]
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,  # noqa: ANN001
    ) -> httpcore.NetworkStream:
        ip = _assert_public_host(host)
        return super().connect_tcp(
            ip, port, timeout=timeout, local_address=local_address, socket_options=socket_options
        )


def _pinned_transport() -> httpx.HTTPTransport:
    transport = httpx.HTTPTransport(retries=0)
    # httpx 0.28 does not take a network backend, so set it on its pool.
    pool = transport._pool  # noqa: SLF001
    if not isinstance(pool, httpcore.ConnectionPool):
        raise RuntimeError("url_fetch: unexpected httpx transport pool")
    pool._network_backend = _PinnedBackend()  # noqa: SLF001
    return transport


# ── fetch (manual redirect loop, guard re-checked per hop) ───────────────────


def _fetch(url: str, *, check_robots: bool = True) -> tuple[str, str]:
    """Return (body_text, content_type_subtype). Manual redirect handling so
    the deny-list + private-IP guard run again on every hop — auto-follow would
    let a public URL 302 us straight at an internal address. `check_robots` is
    disabled for ATS JSON-API calls (a documented endpoint the site's own SPA
    hits, not a crawlable page)."""
    headers = {
        "User-Agent": settings.url_extract_user_agent,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.1",
    }
    timeout = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)
    deadline = time.monotonic() + _TOTAL_DEADLINE_SECONDS
    current = url
    # trust_env=False: a proxy from the environment would resolve the name
    # itself and skip the pinned backend.
    with httpx.Client(
        follow_redirects=False,
        timeout=timeout,
        headers=headers,
        transport=_pinned_transport(),
        trust_env=False,
    ) as client:
        for _ in range(_MAX_REDIRECTS + 1):
            parsed = urlparse(current)
            host = (parsed.hostname or "").lower()
            if parsed.scheme not in ("http", "https") or not host:
                raise _Blocked("bad_url")
            if _host_is_denied(host):
                raise _Blocked("unsupported_source")
            _assert_public_host(host)
            if check_robots and not _robots_allows(client, parsed, deadline):
                raise _Blocked("unsupported_source")
            _check_deadline(deadline)

            with client.stream("GET", current) as resp:
                if resp.is_redirect:
                    loc = resp.headers.get("location")
                    if not loc:
                        raise _Blocked("fetch_failed")
                    current = urljoin(current, loc)
                    continue
                if resp.status_code >= 400:
                    raise _Blocked("fetch_failed")
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if ctype not in _HTML_TYPES and ctype not in _JSON_TYPES:
                    raise _Blocked("no_content")
                return _read_capped(resp, deadline=deadline), ctype
    raise _Blocked("fetch_failed")  # redirect budget exhausted


def _check_deadline(deadline: float | None) -> None:
    if deadline is not None and time.monotonic() > deadline:
        raise _Blocked("fetch_failed")


def _read_capped(
    resp: httpx.Response,
    *,
    deadline: float | None = None,
    max_bytes: int | None = None,
) -> str:
    """Read the body, refusing it past `max_bytes` (default: the configured
    page cap) and giving up once `deadline` passes."""
    cap = settings.url_extract_max_bytes if max_bytes is None else max_bytes
    total = 0
    chunks: list[bytes] = []
    for chunk in resp.iter_bytes():
        _check_deadline(deadline)
        total += len(chunk)
        if total > cap:
            raise _Blocked("too_large")
        chunks.append(chunk)
    return b"".join(chunks).decode(resp.encoding or "utf-8", errors="replace")


def _robots_allows(client: httpx.Client, parsed, deadline: float | None = None) -> bool:  # noqa: ANN001
    """Best-effort robots.txt courtesy check on the page's own origin. Any
    failure (missing file, network error, non-200, oversized body) is treated
    as 'allowed' — we don't hard-fail extraction on a robots hiccup, we just
    respect an explicit Disallow when the site publishes one. The one failure
    that is NOT swallowed is running out of the overall time budget."""
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        with client.stream("GET", robots_url) as r:
            if r.status_code >= 400:
                return True
            text = _read_capped(r, deadline=deadline, max_bytes=_ROBOTS_MAX_BYTES)
    except _Blocked:
        _check_deadline(deadline)  # out of time → abort the whole fetch
        return True  # oversized robots.txt → ignore it
    except Exception:  # noqa: BLE001
        return True
    if not text:
        return True
    rp = RobotFileParser()
    rp.parse(text.splitlines())
    can = rp.can_fetch(settings.url_extract_user_agent, parsed.geturl())
    return bool(can)


# ── extraction ──────────────────────────────────────────────────────────────


def _extract(body: str, content_type: str) -> FetchResult:
    job = _find_job_posting_json(body) if content_type in _JSON_TYPES else _find_job_posting(body)
    if job is not None:
        result = _from_job_posting(job)
        if result.text:
            return result
    if content_type in _HTML_TYPES:
        text = _readability_text(body)
        if text:
            return _finalize(text, None, None, "readability")
    return FetchResult(ok=False, reason="no_content")


def _finalize(text: str, title: str | None, company: str | None, method: str) -> FetchResult:
    text = text.strip()
    return FetchResult(
        ok=True,
        text=text[:_MAX_TEXT_CHARS],
        title=title,
        company=company,
        method=method,
        truncated=len(text) > _MAX_TEXT_CHARS,
    )


def _from_job_posting(obj: dict) -> FetchResult:
    title = _clean(obj.get("title") or obj.get("name"), 300)
    company = _clean(_org_name(obj.get("hiringOrganization")), 200)
    desc = obj.get("description")
    desc_text = _html_to_text(desc) if isinstance(desc, str) else ""
    parts = [p for p in (title, company, desc_text) if p]
    return _finalize("\n\n".join(parts), title, company, "json-ld")


# ── ATS adapters (JS-rendered / API-first job boards) ────────────────────────
#
# Some major ATSs render the JD client-side (Workday, Ashby) or throttle bots on
# their HTML pages, so the generic HTML path returns nothing. Each adapter maps a
# known host to the JSON API the site's own front-end calls, fetches it with the
# same SSRF/size/redirect guards (robots skipped — it's an API, not a crawl), and
# maps the response to a FetchResult. Any miss or failure returns None so
# fetch_job_ad falls through to the generic path — adapters only ever add reach.

_LOCALE_SEG = re.compile(r"^[a-z]{2}-[A-Z]{2}$")


def _path_segments(path: str) -> list[str]:
    return [s for s in path.split("/") if s]


def _fetch_api_json(url: str) -> object | None:
    body, ctype = _fetch(url, check_robots=False)
    if ctype not in _JSON_TYPES:
        return None
    try:
        return json.loads(body)
    except (ValueError, TypeError):
        return None


def _try_ats(parsed) -> FetchResult | None:  # noqa: ANN001
    """Route a known ATS host to its JSON API. None = no match or any failure
    (→ caller falls through to the generic HTML path)."""
    host = (parsed.hostname or "").lower()
    try:
        if host.endswith(".myworkdayjobs.com"):
            url = _workday_api_url(host, parsed.path)
            data = _fetch_api_json(url) if url else None
            return _parse_workday(data) if isinstance(data, dict) else None
        if host in ("boards.greenhouse.io", "job-boards.greenhouse.io"):
            url = _greenhouse_api_url(parsed.path)
            data = _fetch_api_json(url) if url else None
            return _parse_greenhouse(data) if isinstance(data, dict) else None
        if host == "jobs.lever.co":
            url = _lever_api_url(parsed.path)
            data = _fetch_api_json(url) if url else None
            return _parse_lever(data) if isinstance(data, dict) else None
        if host == "jobs.ashbyhq.com":
            built = _ashby_board_url(parsed.path)
            if built:
                board_url, job_id = built
                data = _fetch_api_json(board_url)
                return _parse_ashby(data, job_id) if isinstance(data, dict) else None
    except _Blocked:
        return None  # SSRF / size / etc. on the API host → fall through
    except Exception:  # noqa: BLE001 — an adapter must never break extraction
        log.warning("ATS adapter failed for host=%s", host, exc_info=True)
        return None
    return None


def _workday_api_url(host: str, path: str) -> str | None:
    # Public: https://{tenant}.{wdN}.myworkdayjobs.com/[{locale}/]{site}/job/.../{slug}
    # API:    https://{host}/wday/cxs/{tenant}/{site}/job/{slug}
    tenant = host.split(".")[0]
    segs = _path_segments(path)
    if segs and _LOCALE_SEG.match(segs[0]):
        segs = segs[1:]
    if len(segs) < 2 or "job" not in segs:
        return None
    return f"https://{host}/wday/cxs/{tenant}/{segs[0]}/job/{segs[-1]}"


def _parse_workday(data: dict) -> FetchResult | None:
    info = data.get("jobPostingInfo")
    if not isinstance(info, dict):
        return None
    title = _clean(info.get("title"), 300)
    desc = info.get("jobDescription")
    desc_text = _html_to_text(desc) if isinstance(desc, str) else ""
    if not desc_text:
        return None
    loc = _clean(info.get("location") or info.get("locationsText"), 200)
    parts = [p for p in (title, loc, desc_text) if p]
    return _finalize("\n\n".join(parts), title, None, "workday")


def _greenhouse_api_url(path: str) -> str | None:
    # Public: https://boards.greenhouse.io/{board}/jobs/{id}
    # API:    https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}
    segs = _path_segments(path)
    if len(segs) >= 3 and segs[1] == "jobs" and segs[2].isdigit():
        return f"https://boards-api.greenhouse.io/v1/boards/{segs[0]}/jobs/{segs[2]}"
    return None


def _parse_greenhouse(data: dict) -> FetchResult | None:
    title = _clean(data.get("title"), 300)
    content = data.get("content")
    desc_text = _html_to_text(content) if isinstance(content, str) else ""
    if not desc_text:
        return None
    company = _clean(data.get("company_name"), 200)
    loc_obj = data.get("location")
    loc = _clean(loc_obj.get("name") if isinstance(loc_obj, dict) else None, 200)
    parts = [p for p in (title, company, loc, desc_text) if p]
    return _finalize("\n\n".join(parts), title, company, "greenhouse")


def _lever_api_url(path: str) -> str | None:
    # Public: https://jobs.lever.co/{site}/{id}
    # API:    https://api.lever.co/v0/postings/{site}/{id}?mode=json
    segs = _path_segments(path)
    if len(segs) < 2:
        return None
    return f"https://api.lever.co/v0/postings/{segs[0]}/{segs[1]}?mode=json"


def _parse_lever(data: dict) -> FetchResult | None:
    title = _clean(data.get("text"), 300)
    chunks: list[str] = []
    if isinstance(data.get("description"), str):
        chunks.append(_html_to_text(data["description"]))
    for lst in data.get("lists") or []:
        if isinstance(lst, dict):
            heading = _clean(lst.get("text"), 300)
            if heading:
                chunks.append(heading)
            if isinstance(lst.get("content"), str):
                chunks.append(_html_to_text(lst["content"]))
    if isinstance(data.get("additional"), str) and data["additional"].strip():
        chunks.append(_html_to_text(data["additional"]))
    body = "\n\n".join(c for c in chunks if c)
    if not body:
        return None
    cats = data.get("categories")
    loc = _clean(cats.get("location") if isinstance(cats, dict) else None, 200)
    parts = [p for p in (title, loc, body) if p]
    return _finalize("\n\n".join(parts), title, None, "lever")


def _ashby_board_url(path: str) -> tuple[str, str] | None:
    # Public: https://jobs.ashbyhq.com/{org}/{jobId}
    # API:    https://api.ashbyhq.com/posting-api/job-board/{org}  (whole board)
    segs = _path_segments(path)
    if len(segs) < 2:
        return None
    return (f"https://api.ashbyhq.com/posting-api/job-board/{segs[0]}", segs[1])


def _parse_ashby(data: dict, job_id: str) -> FetchResult | None:
    jobs = data.get("jobs")
    if not isinstance(jobs, list):
        return None
    match = next((j for j in jobs if isinstance(j, dict) and j.get("id") == job_id), None)
    if match is None:
        return None
    title = _clean(match.get("title"), 300)
    desc = match.get("descriptionHtml")
    desc_text = _html_to_text(desc) if isinstance(desc, str) else ""
    if not desc_text:
        return None
    loc = _clean(match.get("location"), 200)
    parts = [p for p in (title, loc, desc_text) if p]
    return _finalize("\n\n".join(parts), title, None, "ashby")


# ── JSON-LD helpers ─────────────────────────────────────────────────────────


def _find_job_posting(html: str) -> dict | None:
    for node in HTMLParser(html).css('script[type="application/ld+json"]'):
        raw = node.text(deep=True, strip=False)
        if not raw or not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            continue
        for obj in _flatten(data):
            if _is_job_posting(obj):
                return obj
    return None


def _find_job_posting_json(body: str) -> dict | None:
    try:
        data = json.loads(body)
    except (ValueError, TypeError):
        return None
    for obj in _flatten(data):
        if _is_job_posting(obj):
            return obj
    return None


def _flatten(data: object):
    """Yield every dict in a JSON-LD blob — lists, and `@graph` containers
    (the wrapper most ATS platforms emit) included."""
    if isinstance(data, list):
        for item in data:
            yield from _flatten(item)
    elif isinstance(data, dict):
        graph = data.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                yield from _flatten(item)
        yield data


def _is_job_posting(obj: object) -> bool:
    if not isinstance(obj, dict):
        return False
    t = obj.get("@type")
    types = t if isinstance(t, list) else [t]
    return any(isinstance(x, str) and x.lower() == "jobposting" for x in types)


def _org_name(org: object) -> str | None:
    if isinstance(org, dict):
        name = org.get("name")
        return name if isinstance(name, str) else None
    if isinstance(org, str):
        return org
    return None


# ── readability fallback ────────────────────────────────────────────────────

_STRIP_TAGS = ("script", "style", "noscript", "nav", "footer", "header", "svg", "form", "aside")

# Tags that force a line break. selectolax doesn't merge adjacent text nodes, so
# `text(separator="\n")` would split a sentence on every inline tag (<b>, <a>);
# `separator=" "` would flatten lists + paragraphs to one line. So we walk the
# tree and break only on block-level elements, keeping inline runs intact.
_BLOCK_TAGS = {
    "p", "div", "li", "ul", "ol", "section", "article", "header", "footer", "main",
    "aside", "nav", "h1", "h2", "h3", "h4", "h5", "h6", "br", "tr", "table", "thead",
    "tbody", "blockquote", "pre", "hr", "dl", "dt", "dd", "figure", "form",
}


def _node_to_text(root) -> str:  # noqa: ANN001
    """Document-order text with newlines at block boundaries and original
    spacing preserved within a block (so '<p>Build <b>great</b> things.</p>'
    becomes one line, while '<li>'s become separate lines)."""
    out: list[str] = []
    cur: list[str] = []

    def _flush() -> None:
        if cur:
            out.append("".join(cur))
            cur.clear()

    for node in root.traverse(include_text=True):
        if node.tag == "-text":
            txt = node.text(deep=False, strip=False, separator="")
            if txt:
                cur.append(txt)
        elif node.tag in _BLOCK_TAGS:
            _flush()
    _flush()
    return _collapse("\n".join(out))


def _readability_text(html: str) -> str:
    tree = HTMLParser(html)
    for sel in _STRIP_TAGS:
        for node in tree.css(sel):
            node.decompose()
    main = tree.css_first("main") or tree.css_first("article") or tree.body
    if main is None:
        return ""
    return _node_to_text(main)


def _html_to_text(fragment: str) -> str:
    # JobPosting.description is usually an HTML string; render it to text.
    # Plain-text descriptions pass through unchanged. Some ATSs (e.g. Uber)
    # entity-escape the markup inside the JSON-LD string ("&lt;p&gt;…"); a single
    # parse would surface those as literal "<p>" text, so unescape first to turn
    # them back into real tags the block-aware walker can strip. Real-HTML
    # descriptions are unaffected — their entities just decode one step earlier.
    tree = HTMLParser(html.unescape(fragment))
    root = tree.body or tree.root
    return _node_to_text(root) if root is not None else ""


def _collapse(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines()]
    out: list[str] = []
    blanks = 0
    for ln in lines:
        if ln:
            blanks = 0
            out.append(ln)
        else:
            blanks += 1
            if blanks <= 1:  # collapse runs of blank lines to one
                out.append("")
    return "\n".join(out).strip()


def _clean(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    # Decode HTML entities before whitespace-collapsing: some ATSs entity-escape
    # even the title/company ("Strategy &amp; Operations"), and unescaping first
    # lets a decoded &nbsp; collapse with the rest of the run.
    cleaned = " ".join(html.unescape(value).split())[:limit].strip()
    return cleaned or None
