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
1. `serve_artifact(frameable=True)` emits the relaxed framing headers.
2. `serve_artifact` without `frameable` emits neither (downloads and the
   other artefact routes stay on the middleware's DENY default).
3. The middleware applies its framing headers via `setdefault` — direct
   assignment would silently clobber the endpoint's override.

Post cloud-migration the framing headers live on the local-stream path of
`app.api.artifacts.serve_artifact` (the DB stores an object key now, not a
path). `serve_artifact` imports only FastAPI + the storage service — no
`anthropic` SDK — so these unit tests need no importorskip. They use the
`local_storage` fixture so the served bytes actually exist (the stream path
404s an absent key). The source/AST guards (3 and the inline-only wiring
check) stay dependency-free and run everywhere.
"""

from __future__ import annotations

import ast
from pathlib import Path

_APP = Path(__file__).resolve().parents[2] / "app"


def test_frameable_response_allows_same_origin_only(local_storage) -> None:
    from app.api.artifacts import serve_artifact
    from app.services.pdf import PDF_MIME

    key = "acct/CV.pdf"
    local_storage.put_object(key, b"%PDF-1.7 fake", PDF_MIME)
    resp = serve_artifact(
        key, PDF_MIME, "CV.pdf", disposition="inline", frameable=True,
    )
    assert resp.headers["X-Frame-Options"] == "SAMEORIGIN"
    csp = resp.headers["Content-Security-Policy"]
    assert "frame-ancestors 'self'" in csp
    # Same-origin only — never open framing entirely.
    assert "frame-ancestors *" not in csp


def test_default_response_sets_no_framing_headers(local_storage) -> None:
    """Non-frameable artefacts (DOCX, ?download=1) must not carry
    endpoint-level framing headers — they inherit the middleware's
    DENY / 'none' via setdefault."""
    from app.api.artifacts import serve_artifact
    from app.services.pdf import DOCX_MIME

    key = "acct/CV.docx"
    local_storage.put_object(key, b"PK\x03\x04 fake docx", DOCX_MIME)
    resp = serve_artifact(key, DOCX_MIME, "CV.docx")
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
