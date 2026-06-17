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
Residual risk: DNS rebinding between our `getaddrinfo` check and httpx's own
resolution at connect time — accepted for an authenticated, subscription-gated
endpoint and flagged for the security-auditor pass (see ADR). This module is
pure (no DB) so it unit-tests against httpx.MockTransport.
"""
from __future__ import annotations

import html
import ipaddress
import json
import logging
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from selectolax.parser import HTMLParser

from app.config import settings

log = logging.getLogger(__name__)

# Mirrors api/jobs.py::_MAX_PASTED_JD_CHARS. Defined locally rather than
# imported because services must not depend on the api layer (layering rule,
# docs/10-conventions.md). Keep the two in lock-step.
_MAX_TEXT_CHARS = 50_000
_MAX_REDIRECTS = 3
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
    method: str | None = None  # "json-ld" | "readability"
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
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local  # incl. 169.254.169.254 cloud metadata + fe80::/10
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def _assert_public_host(host: str) -> None:
    """Resolve `host` and raise _Blocked unless every address is public.
    Rejecting on *any* private result closes the dual-A-record trick (one
    public, one private) — we never connect if a private address is in play."""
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


# ── fetch (manual redirect loop, guard re-checked per hop) ───────────────────


def _fetch(url: str) -> tuple[str, str]:
    """Return (body_text, content_type_subtype). Manual redirect handling so
    the deny-list + private-IP guard run again on every hop — auto-follow would
    let a public URL 302 us straight at an internal address."""
    headers = {
        "User-Agent": settings.url_extract_user_agent,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.1",
    }
    timeout = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)
    current = url
    with httpx.Client(follow_redirects=False, timeout=timeout, headers=headers) as client:
        for _ in range(_MAX_REDIRECTS + 1):
            parsed = urlparse(current)
            host = (parsed.hostname or "").lower()
            if parsed.scheme not in ("http", "https") or not host:
                raise _Blocked("bad_url")
            if _host_is_denied(host):
                raise _Blocked("unsupported_source")
            _assert_public_host(host)
            if not _robots_allows(client, parsed):
                raise _Blocked("unsupported_source")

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
                return _read_capped(resp), ctype
    raise _Blocked("fetch_failed")  # redirect budget exhausted


def _read_capped(resp: httpx.Response) -> str:
    total = 0
    chunks: list[bytes] = []
    for chunk in resp.iter_bytes():
        total += len(chunk)
        if total > settings.url_extract_max_bytes:
            raise _Blocked("too_large")
        chunks.append(chunk)
    return b"".join(chunks).decode(resp.encoding or "utf-8", errors="replace")


def _robots_allows(client: httpx.Client, parsed) -> bool:  # noqa: ANN001
    """Best-effort robots.txt courtesy check on the page's own origin. Any
    failure (missing file, network error, non-200) is treated as 'allowed' —
    we don't hard-fail extraction on a robots hiccup, we just respect an
    explicit Disallow when the site publishes one."""
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        r = client.get(robots_url)
    except Exception:  # noqa: BLE001
        return True
    if r.status_code >= 400 or not r.text:
        return True
    rp = RobotFileParser()
    rp.parse(r.text.splitlines())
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
