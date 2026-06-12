"""Regression guard: the PDF iframe previews must stay frameable.

The security middleware (main.py, P1-7) defaults every response to
`X-Frame-Options: DENY` / `frame-ancestors 'none'`. That blocked the
same-origin `<iframe>` preview in TailoringView — Chrome rendered
"clarumen.example.com refused to connect" in the PDF pane (user-reported
2026-06-12). The fix: `serve_cv_pdf` sets SAMEORIGIN / 'self' on the
inline response, which wins because the middleware uses `setdefault`.
`serve_cover_letter_pdf` adopted the same contract for the CoverLetterView
preview (cover-letter revamp, 2026-06-12).

Three invariants pinned here, each able to break the preview on its own:
1. `_file_response(frameable=True)` emits the relaxed framing headers.
2. `_file_response` without `frameable` emits neither (downloads and the
   other artefact routes stay on the middleware's DENY default).
3. The middleware applies its framing headers via `setdefault` — direct
   assignment would silently clobber the endpoint's override.

Importing `app.api.jobs` drags in `app.agents` → the `anthropic` SDK,
which isn't on every dev machine — so the two `_file_response` unit tests
`importorskip` it (mirroring tests/services/test_pdf_pages.py and its
weasyprint guard); they run in CI. The source/AST guards (3 and the
inline-only wiring check) stay dependency-free and run everywhere.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_APP = Path(__file__).resolve().parents[2] / "app"


def _import_file_response():
    pytest.importorskip("anthropic")
    from app.api.jobs import _file_response

    return _file_response


def test_frameable_response_allows_same_origin_only() -> None:
    _file_response = _import_file_response()
    resp = _file_response(
        "ignored.pdf", "application/pdf", "CV.pdf",
        disposition="inline", frameable=True,
    )
    assert resp.headers["X-Frame-Options"] == "SAMEORIGIN"
    csp = resp.headers["Content-Security-Policy"]
    assert "frame-ancestors 'self'" in csp
    # Same-origin only — never open framing entirely.
    assert "frame-ancestors *" not in csp


def test_default_response_sets_no_framing_headers() -> None:
    """Non-frameable artefacts (DOCX, ?download=1) must not carry
    endpoint-level framing headers — they inherit the middleware's
    DENY / 'none' via setdefault."""
    _file_response = _import_file_response()
    resp = _file_response("ignored.docx", "application/msword", "CV.docx")
    assert "X-Frame-Options" not in resp.headers
    assert "Content-Security-Policy" not in resp.headers


def test_pdf_routes_are_frameable_only_when_inline() -> None:
    """Both inline previews (CV + cover letter) get `frameable=not download`:
    iframe works, explicit downloads keep the strict default."""
    src = (_APP / "api" / "jobs.py").read_text(encoding="utf-8")
    assert src.count("frameable=not download") == 2, (
        "serve_cv_pdf / serve_cover_letter_pdf no longer both tie frameable "
        "to the inline path — an iframe preview will show 'refused to connect'"
    )


def test_security_middleware_uses_setdefault_for_framing_headers() -> None:
    """The endpoint override only works because the middleware defers to
    already-set headers. If `h.setdefault("X-Frame-Options", ...)` becomes
    `h["X-Frame-Options"] = ...`, the override is clobbered with no error.
    """
    tree = ast.parse((_APP / "main.py").read_text(encoding="utf-8"))
    setdefault_keys: set[str] = set()
    assigned_keys: set[str] = set()
    for node in ast.walk(tree):
        # h.setdefault("Header-Name", ...)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "setdefault"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            setdefault_keys.add(node.args[0].value)
        # h["Header-Name"] = ...
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Subscript)
            and isinstance(node.targets[0].slice, ast.Constant)
            and isinstance(node.targets[0].slice.value, str)
        ):
            assigned_keys.add(node.targets[0].slice.value)

    for header in ("X-Frame-Options", "Content-Security-Policy"):
        assert header in setdefault_keys, (
            f"{header} no longer applied via setdefault in main.py"
        )
        assert header not in assigned_keys, (
            f"{header} is directly assigned somewhere in main.py — "
            "this clobbers the serve_cv_pdf frameable override"
        )
