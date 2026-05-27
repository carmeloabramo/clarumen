"""Static guard on the B14 signup simplification.

The signup form no longer shows a CV-language picker. When the client
sends only ``interface_language`` (auto-detected from the browser), the
backend must default ``cv_language`` to match it — without this fallback,
a single-field signup would leave new accounts with ``cv_language='en'``
even when the user's browser is in Italian / Spanish / French, which
would silently produce English CVs for non-English users on day one.

This test walks ``api/auth.py::request_magic_link`` and asserts the
fallback chain is present in the create-account branch. Same AST-only
primitive as ``test_funnel_wiring.py`` / ``test_rate_limit_wiring.py`` —
no DB, no app boot, runs anywhere ``ast.parse`` runs.

If a future PR refactors this handler and silently drops the fallback,
this test fires immediately.
"""
from __future__ import annotations

import ast
from pathlib import Path

_AUTH_PY = (
    Path(__file__).resolve().parents[2] / "app" / "api" / "auth.py"
)
# Parse once at import time so both tests (and any future ones in this
# module) share a single AST. The file is read-only as far as the tests
# are concerned — re-parsing per test would just be wasted I/O.
_AUTH_TREE = ast.parse(_AUTH_PY.read_text(encoding="utf-8"))


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def test_request_magic_link_inherits_cv_language_from_interface() -> None:
    """The cv_language fallback must chain through requested_interface
    before defaulting to 'en'. AST-walks every BoolOp inside the handler
    and looks for a chain of ``requested_cv or requested_interface or "en"``
    — name order matters (``requested_cv`` first, then the fallback).
    """
    fn = _find_function(_AUTH_TREE, "request_magic_link")

    for node in ast.walk(fn):
        if not isinstance(node, ast.BoolOp) or not isinstance(node.op, ast.Or):
            continue
        # We're looking for a chain whose first operand is the Name
        # `requested_cv`. The simplest representation is a single BoolOp
        # with `values = [Name('requested_cv'), Name('requested_interface'),
        # Constant('en')]`. Python's parser may flatten or nest these, so
        # we walk the values flat and check membership.
        flat_names: list[str] = []
        flat_consts: list[object] = []
        for v in node.values:
            if isinstance(v, ast.Name):
                flat_names.append(v.id)
            elif isinstance(v, ast.Constant):
                flat_consts.append(v.value)
        if (
            "requested_cv" in flat_names
            and "requested_interface" in flat_names
            and "en" in flat_consts
            and flat_names.index("requested_cv") < flat_names.index("requested_interface")
        ):
            return

    raise AssertionError(
        "api/auth.py::request_magic_link is missing the B14 fallback "
        "chain `requested_cv or requested_interface or \"en\"` — a "
        "single-field signup would silently land cv_language='en' for "
        "non-English browsers."
    )


def test_request_magic_link_still_defaults_interface_to_en() -> None:
    """Interface language still falls back to 'en' when neither field is
    supplied — this is the parallel guard so a future refactor doesn't
    accidentally drop the interface_language safety net while reshuffling
    the cv_language fallback.
    """
    fn = _find_function(_AUTH_TREE, "request_magic_link")

    for node in ast.walk(fn):
        if not isinstance(node, ast.BoolOp) or not isinstance(node.op, ast.Or):
            continue
        flat_names: list[str] = []
        flat_consts: list[object] = []
        for v in node.values:
            if isinstance(v, ast.Name):
                flat_names.append(v.id)
            elif isinstance(v, ast.Constant):
                flat_consts.append(v.value)
        if (
            flat_names == ["requested_interface"]
            and flat_consts == ["en"]
        ):
            return

    raise AssertionError(
        "api/auth.py::request_magic_link is missing the "
        "`requested_interface or \"en\"` interface-language safety net."
    )
