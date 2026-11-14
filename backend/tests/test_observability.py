"""Tests for app.observability — the Sentry scrub hook and shared init.

Two things here are load-bearing enough to deserve pinning.

The scrub hook is the only thing standing between a magic-link token and
permanent storage in a third-party system (pre-launch security audit P0 #9).
It **fails closed** — any exception drops the event entirely — which is the
right trade for a token-leak guard but means a bug in it silently discards
*every* production error. Nothing would page us; Sentry would simply go quiet.
The manual smoke test cannot catch this either, because that test initialises a
bare client with no `before_send`. So the fail-closed path is asserted directly.

The wiring guards exist because this module was created (2026-08-22) precisely
*because* the worker and cron never called `init()`. Ten `log.exception` /
`log.error` sites reported to nobody. A refactor that drops those two calls
would recreate the exact silence this module was written to end, and would look
like nothing at all in a diff.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.observability import _environment, _release, _scrub_url, init_sentry, scrub_event

_OBSERVABILITY_PY = Path(__file__).resolve().parents[1] / "app" / "observability.py"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # The magic-link token — the reason this hook exists. Key survives so the
        # request shape stays legible in Sentry; only the value is destroyed.
        (
            "https://clarumen.com/api/auth/verify?token=abc123",
            "https://clarumen.com/api/auth/verify?token=[REDACTED]",
        ),
        # Case-insensitive: Sentry does not normalise query-param casing.
        ("https://x.dev/?TOKEN=abc", "https://x.dev/?TOKEN=[REDACTED]"),
        ("https://x.dev/?Api_Key=abc", "https://x.dev/?Api_Key=[REDACTED]"),
        # The other sensitive keys.
        ("https://x.dev/?password=hunter2", "https://x.dev/?password=[REDACTED]"),
        ("https://x.dev/?secret=s3cr3t", "https://x.dev/?secret=[REDACTED]"),
        ("https://x.dev/?authorization=Bearer+x", "https://x.dev/?authorization=[REDACTED]"),
        # Non-sensitive params are untouched — over-scrubbing destroys the
        # debugging value the tool is for.
        ("https://x.dev/api/jobs?page=2&sort=desc", "https://x.dev/api/jobs?page=2&sort=desc"),
        # Mixed: scrub the one, keep the other, and stop at the & boundary.
        ("https://x.dev/?token=abc&page=2", "https://x.dev/?token=[REDACTED]&page=2"),
        # A param merely *containing* a sensitive name is still matched — the
        # regex finds `token=abc` inside `csrf_token=abc`, so the prefix survives
        # and the value dies. Documented, not accidental: for this hook
        # over-redaction is the safe direction.
        ("https://x.dev/?csrf_token=abc", "https://x.dev/?csrf_token=[REDACTED]"),
        # Degenerate input.
        ("https://x.dev/api/jobs", "https://x.dev/api/jobs"),
        ("", ""),
    ],
)
def test_scrub_url(raw: str, expected: str) -> None:
    assert _scrub_url(raw) == expected


def test_scrub_event_redacts_the_request_url() -> None:
    event = {"request": {"url": "https://clarumen.com/verify?token=leaky"}}
    assert scrub_event(event, {})["request"]["url"].endswith("token=[REDACTED]")


def test_scrub_event_redacts_the_query_string() -> None:
    """Sentry sends the query separately from the URL depending on integration —
    both carry the token, so both are scrubbed."""
    event = {"request": {"query_string": "token=leaky&page=2"}}
    assert scrub_event(event, {})["request"]["query_string"] == "token=[REDACTED]&page=2"


def test_scrub_event_redacts_breadcrumb_urls() -> None:
    """Breadcrumbs capture the HTTP transitions *before* the error. A magic-link
    click that later 500s leaves the token here, not in request.url."""
    event = {
        "breadcrumbs": {
            "values": [
                {"data": {"url": "https://clarumen.com/verify?token=leaky"}},
                {"data": {"url": "https://clarumen.com/api/jobs?page=2"}},
                {"data": {}},
                {},
            ]
        }
    }
    crumbs = scrub_event(event, {})["breadcrumbs"]["values"]
    assert crumbs[0]["data"]["url"].endswith("token=[REDACTED]")
    assert crumbs[1]["data"]["url"].endswith("page=2"), "non-sensitive breadcrumb was mangled"


def test_a_clean_event_passes_through_unchanged() -> None:
    """Guards the other direction: a hook that eats healthy events is as bad as
    one that leaks, because the failure mode is identical — silence."""
    event = {"request": {"url": "https://clarumen.com/api/jobs?page=2"}, "level": "error"}
    assert scrub_event(event, {}) == {
        "request": {"url": "https://clarumen.com/api/jobs?page=2"},
        "level": "error",
    }


@pytest.mark.parametrize(
    ("event", "why"),
    [
        ({"request": ["not", "a", "dict"]}, "request is a list, so .get raises"),
        ({"breadcrumbs": ["not", "a", "dict"]}, "breadcrumbs is a list, so .get raises"),
    ],
)
def test_scrub_event_fails_closed(event: dict, why: str) -> None:
    """A malformed event must be DROPPED, not passed through half-scrubbed.

    This is the single most important assertion in the file. If a future SDK
    version changes the event shape, the hook must lose the event rather than
    forward an unscrubbed one — the error is still in the application logs, but
    a leaked token in Sentry is unrecoverable.
    """
    assert scrub_event(event, {}) is None, why


def test_init_sentry_is_a_no_op_without_a_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    """Local dev, CI and tests have no DSN and must not blow up.

    `delenv` rather than trusting the ambient environment: tests/conftest.py uses
    `os.environ.setdefault` and does not pin SENTRY_DSN, so a developer with a
    real DSN exported — or loaded from the gitignored backend/.env — would
    otherwise flip this result and initialise a live client from the test suite.
    """
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert init_sentry("test") is False


class TestBuildMetadata:
    """`release` and `environment` are what make an error attributable to a deploy."""

    def test_release_matches_the_short_sha_api_version_reports(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Same 12-char truncation as api/health.py::version(), so a Sentry
        release can be compared directly against `GET /api/version`."""
        monkeypatch.setenv("RENDER_GIT_COMMIT", "0123456789abcdef0123")
        assert _release() == "0123456789ab"

    def test_release_is_none_rather_than_unknown_when_unset(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sentry treats an absent release differently from the literal string
        "unknown"; a thousand events tagged unknown is worse than none."""
        monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
        assert _release() is None

    def test_environment_is_production_on_render(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("SENTRY_ENVIRONMENT", raising=False)
        monkeypatch.setenv("RENDER_SERVICE_NAME", "clarumen-worker")
        assert _environment() == "production"

    def test_environment_is_local_off_render(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("SENTRY_ENVIRONMENT", raising=False)
        monkeypatch.delenv("RENDER_SERVICE_NAME", raising=False)
        assert _environment() == "local"

    def test_explicit_environment_wins(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """So adding staging (B8) needs no code change."""
        monkeypatch.setenv("RENDER_SERVICE_NAME", "clarumen-api")
        monkeypatch.setenv("SENTRY_ENVIRONMENT", "staging")
        assert _environment() == "staging"


class TestEntrypointWiring:
    """All three processes must initialise Sentry, and this module must stay
    importable by the worker without dragging FastAPI in.

    Source inspection rather than execution, matching TestWorkerWiring in
    tests/services/test_backup_monitor.py — booting the worker or the cron would
    open DB sessions and spawn threads to assert one line.
    """

    def test_worker_main_initialises_sentry(self) -> None:
        import inspect

        from app import worker

        assert "init_sentry" in inspect.getsource(worker.main), (
            "worker errors would report to nobody"
        )

    def test_cron_main_initialises_sentry(self) -> None:
        import inspect

        from app import cron

        assert "init_sentry" in inspect.getsource(cron.main), (
            "a cron job that dies at 03:00 would tell nobody"
        )

    def test_module_level_imports_never_pull_in_fastapi(self) -> None:
        """worker.py avoids importing app.main specifically so the worker process
        does not load the whole FastAPI app for a log formatter. If the FastAPI
        integration import escapes to module level here, that constraint breaks
        silently — the worker still runs, just heavier.

        AST rather than sys.modules: by the time this test runs, another test
        module has already imported app.main, so sys.modules proves nothing.
        """
        tree = ast.parse(_OBSERVABILITY_PY.read_text(encoding="utf-8"))
        top_level: list[str] = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                top_level.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                top_level.append(node.module)

        offenders = [m for m in top_level if "fastapi" in m or "sqlalchemy" in m]
        assert not offenders, f"must be imported lazily, not at module level: {offenders}"


# ── frame locals and free-text tokens (pre-launch audit #9) ──────────────────


def test_scrub_event_deletes_frame_locals_and_redacts_messages() -> None:
    from app.observability import scrub_event

    event = {
        "message": "mail failed for https://clarumen.com/verify?token=abc123 today",
        "logentry": {"message": "link token=abc123", "formatted": "link token=abc123"},
        "breadcrumbs": {"values": [{"message": "sent token=abc123", "data": {}}]},
        "exception": {
            "values": [
                {
                    "value": "SES rejected <a href='https://x/verify?token=abc123'>",
                    "stacktrace": {
                        "frames": [
                            {"function": "request_magic_link", "vars": {"raw": "abc123"}},
                            {"function": "_send", "vars": {"html": "…token=abc123…"}},
                        ]
                    },
                }
            ]
        },
    }
    out = scrub_event(event, {})
    assert out is not None
    assert "abc123" not in repr(out)
    assert "today" in out["message"], "only the value is redacted, not the sentence"
    for frame in out["exception"]["values"][0]["stacktrace"]["frames"]:
        assert "vars" not in frame
        assert frame["function"]  # the stack trace itself is kept


def test_init_sentry_disables_local_variable_capture() -> None:
    """Source guard: the SDK default is True, so dropping this argument
    silently re-opens the leak."""
    src = (Path(__file__).resolve().parents[1] / "app" / "observability.py").read_text(
        encoding="utf-8"
    )
    init_call = src[src.index("sentry_sdk.init(") :]
    init_call = init_call[: init_call.index("\n    )") ]
    assert "include_local_variables=False" in init_call
