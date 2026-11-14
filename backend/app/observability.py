"""Sentry wiring shared by all three entrypoints (API, worker, cron).

Sentry went live 2026-08-22 (B6, EU project). Until then the SDK was initialised
in `main.py` only, so exceptions raised in `app.worker` and `app.cron` — ten
`log.exception` / `log.error` sites between them, including the backup-staleness
monitor — were swallowed into Render's log stream and paged to nobody. Both
processes already had `SENTRY_DSN` in their environment (all three services pull
`fromGroup: clarumen-config`); they simply never called `init()`.

**Why a separate module rather than importing the block from `main.py`.**
`worker.py` deliberately avoids importing `app.main` at all, because that drags
the entire FastAPI app in for a log formatter — see the note at the top of
`worker.py`. This module imports only stdlib plus `sentry_sdk`, and the FastAPI
integration import lives *inside* the branch that needs it, so
`import app.observability` never pulls FastAPI into the worker. There is a test
pinning exactly that.

The scrub hook is the security-critical half and the real reason this lives in
one place: three copies of a token-redaction regex is three chances to drift.
"""

from __future__ import annotations

import logging
import os
import re

log = logging.getLogger(__name__)

# Query parameters that must never reach Sentry. `token` is the magic-link
# token — already captured by nginx access logs, browser history, etc., but
# Sentry is the one place we can scrub. Pre-launch security audit P0 #9.
_SENSITIVE_QUERY_PARAMS = re.compile(
    r"(?i)(token|api_key|password|secret|authorization)=[^&]*"
)


def _redact(match: re.Match[str]) -> str:
    """`token=abc123` → `token=[REDACTED]`. Keeps the key so the shape of the
    request stays legible in Sentry; only the value is destroyed."""
    return match.group(0).split("=", 1)[0] + "=[REDACTED]"


def _scrub_url(url: str) -> str:
    """Replace the VALUES of sensitive query parameters with [REDACTED].
    Operates on the URL string so it works regardless of how Sentry
    represents the request (str vs split dict)."""
    return _SENSITIVE_QUERY_PARAMS.sub(_redact, url)


# Same keys, for free text (exception messages, log lines) rather than a URL:
# the value stops at whitespace, quotes or markup instead of running to the
# next `&`, so the rest of the sentence survives.
_SENSITIVE_IN_TEXT = re.compile(
    r"(?i)(token|api_key|password|secret|authorization)=[^&\s\"'<>]*"
)


def _scrub_text(text: str) -> str:
    return _SENSITIVE_IN_TEXT.sub(_redact, text)


def _scrub_exception_frames(event: dict) -> None:
    """Redact tokens in exception / log messages and delete captured locals.

    `include_local_variables=False` at init already stops the SDK collecting
    frame locals; deleting `vars` here as well means a future init change, or
    an integration that attaches them anyway, cannot quietly put a live
    magic-link token (`raw`, `link`, `html` in the auth + mailer frames) or a
    coach message back into Sentry. Pre-launch audit #9.
    """
    if isinstance(event.get("message"), str):
        event["message"] = _scrub_text(event["message"])
    logentry = event.get("logentry") or {}
    for key in ("message", "formatted"):
        if isinstance(logentry.get(key), str):
            logentry[key] = _scrub_text(logentry[key])
    containers = [event.get("exception") or {}, event.get("threads") or {}]
    for container in containers:
        for item in container.get("values", []) or []:
            if isinstance(item.get("value"), str):
                item["value"] = _scrub_text(item["value"])
            for frame in (item.get("stacktrace") or {}).get("frames", []) or []:
                frame.pop("vars", None)


def scrub_event(event: dict, _hint: dict) -> dict | None:
    """Strip magic-link tokens (and other obviously-sensitive query params)
    from anything Sentry would persist. Scrubs both the top-level request
    URL and the breadcrumbs that captured pre-error HTTP transitions.

    Fails CLOSED on scrub error — returns None to drop the event entirely.
    A scrub-hook bug or a future Sentry SDK shape change would otherwise
    silently re-open the exact token-leak vulnerability this hook was
    written to close. Dropping the event is a recoverable loss (the error
    is also in application logs via log.warning); a leaked magic-link
    token in Sentry is not.

    The failure is logged at WARNING, not ERROR, and that is deliberate:
    `LoggingIntegration` promotes ERROR records to Sentry events, so an
    error-level log here would feed itself — scrub fails, error logged, new
    event, scrub fails again. WARNING keeps that loop closed.
    """
    try:
        req = event.get("request") or {}
        if isinstance(req.get("url"), str):
            req["url"] = _scrub_url(req["url"])
        if isinstance(req.get("query_string"), str):
            req["query_string"] = _SENSITIVE_QUERY_PARAMS.sub(_redact, req["query_string"])
        for crumb in event.get("breadcrumbs", {}).get("values", []) or []:
            data = crumb.get("data") or {}
            if isinstance(data.get("url"), str):
                data["url"] = _scrub_url(data["url"])
            if isinstance(crumb.get("message"), str):
                crumb["message"] = _scrub_text(crumb["message"])
        _scrub_exception_frames(event)
    except Exception:  # pragma: no cover - defensive, exercised by test_observability
        log.warning("Sentry before_send scrub failed (event dropped)", exc_info=True)
        return None
    return event


def _release() -> str | None:
    """The 12-char short SHA, matching what `GET /api/version` reports.

    Deliberately the same truncation as `api/health.py::version()` so an error's
    `release` in Sentry can be pasted straight into a comparison with the running
    build. Returns None (rather than "unknown") when unset — Sentry treats an
    absent release differently from a literal string, and a thousand events
    tagged `release=unknown` is worse than no release at all.
    """
    commit = os.environ.get("RENDER_GIT_COMMIT")
    return commit[:12] if commit else None


def _environment() -> str:
    """`production` on Render, `local` otherwise, overridable.

    There is no staging yet — every service deploys from `main` — so presence of
    `RENDER_SERVICE_NAME` is a sufficient discriminator today. `SENTRY_ENVIRONMENT`
    is honoured first so that adding a staging environment (B8) needs no code change.
    """
    explicit = os.environ.get("SENTRY_ENVIRONMENT")
    if explicit:
        return explicit
    return "production" if os.environ.get("RENDER_SERVICE_NAME") else "local"


def init_sentry(component: str, *, fastapi: bool = False) -> bool:
    """Initialise Sentry for one process. Returns True if it actually started.

    `component` is attached as a tag to every event so API / worker / cron errors
    are separable in the Issues view — without it, a `log.exception` from the
    reaper loop is indistinguishable from a request handler blowing up.

    No-ops and returns False when `SENTRY_DSN` is unset (local dev, CI, tests) or
    when `sentry_sdk` is not installed, preserving the opt-in behaviour the API
    has had since the DSN was first wired.

    Call this AFTER logging is configured. `LoggingIntegration` attaches a handler
    to the root logger, and `logging.basicConfig` is a no-op once handlers exist —
    inverting the order would silently drop the process's own log formatting.
    """
    dsn = os.environ.get("SENTRY_DSN", "")
    if not dsn:
        return False

    try:
        import sentry_sdk
    except ImportError:
        log.warning("SENTRY_DSN set but sentry-sdk not installed — skipping")
        return False

    integrations = []
    if fastapi:
        # Imported here, never at module level: the worker must be able to
        # import this module without pulling FastAPI into its process.
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration

        integrations = [FastApiIntegration(), SqlalchemyIntegration()]

    sentry_sdk.init(
        dsn=dsn,
        integrations=integrations,
        traces_sample_rate=0.1,
        send_default_pii=False,
        # The SDK default is True: every frame of a captured exception ships
        # its local variables. In this codebase those locals include live
        # magic-link tokens and Art. 9 coach messages, under names the SDK's
        # own scrubber does not recognise. Stack traces stay; values do not.
        include_local_variables=False,
        before_send=scrub_event,
        release=_release(),
        environment=_environment(),
    )
    # Global scope, not `sentry_sdk.set_tag`: the latter writes to the current
    # scope, which is contextvar-based and therefore thread-local. The worker
    # runs one thread per assessment loop plus reaper/heartbeat/staleness, so a
    # current-scope tag would label main-thread events only.
    sentry_sdk.get_global_scope().set_tag("component", component)
    return True
