"""Sanitise user-supplied URLs that the UI later renders as links.

A stored string that ends up in an `<a href>` is a script-injection sink:
`javascript:…` (or `data:`, `vbscript:`) runs in the page's origin when
clicked. Two such fields existed with no scheme check — feedback `url`
(rendered on /admin/feedback, so the victim is an admin) and job
`source_url` (rendered on the job page; self-only today, cross-account once
a coach can open a client's job). Pre-launch audit, 2026-11-13.

These helpers *normalise* rather than reject: a job is still created when the
pasted link is junk, it simply carries no link.
"""
from __future__ import annotations

import re

_HTTP_URL = re.compile(r"^https?://[^\s<>\"']+$", re.IGNORECASE)
# "host.tld/…" typed without a scheme: letters/digits/dots/hyphens, a dot,
# then optional path. Anything containing ":" before the first "/" is some
# other scheme (javascript:, data:, mailto:) and is not rescued.
_BARE_HOST = re.compile(r"^[a-z0-9.-]+\.[a-z]{2,}(?:[/?#][^\s<>\"']*)?$", re.IGNORECASE)
# Same-site path as sent by the feedback dialog (pathname + search). A
# leading "//" is a protocol-relative URL to another host, so it is excluded.
_LOCAL_PATH = re.compile(r"^/(?!/)[^\s<>\"']*$")


def safe_http_url(value: str | None) -> str:
    """Return `value` if it is an http(s) URL, upgrade a bare `host/path` to
    https, and return "" for everything else."""
    v = (value or "").strip()
    if not v:
        return ""
    if _HTTP_URL.match(v):
        return v
    if _BARE_HOST.match(v):
        return f"https://{v}"
    return ""


def safe_link_or_path(value: str | None) -> str | None:
    """http(s) URL or same-site path, else None."""
    v = (value or "").strip()
    if not v:
        return None
    if _LOCAL_PATH.match(v) or _HTTP_URL.match(v):
        return v
    return None
