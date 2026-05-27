"""Static guard on POST /funnel/upgrade-click (Bucket B B18).

The endpoint must (a) be rate-limited per-account and (b) emit a
``track("upgrade_click", ...)`` call. AST walks ``api/funnel.py``;
fails loudly if either is dropped.

Same shape as ``test_rate_limit_wiring.py`` + ``test_funnel_wiring.py``.
"""
from __future__ import annotations

import ast
from pathlib import Path

_FUNNEL_PY = (
    Path(__file__).resolve().parents[2] / "app" / "api" / "funnel.py"
)


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found in funnel.py")


def test_upgrade_click_handler_exists() -> None:
    tree = ast.parse(_FUNNEL_PY.read_text(encoding="utf-8"))
    _find_function(tree, "upgrade_click")


def test_upgrade_click_emits_track_event() -> None:
    tree = ast.parse(_FUNNEL_PY.read_text(encoding="utf-8"))
    fn = _find_function(tree, "upgrade_click")
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_track = (
            (isinstance(func, ast.Name) and func.id == "track")
            or (isinstance(func, ast.Attribute) and func.attr == "track")
        )
        if not is_track or not node.args:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and first.value == "upgrade_clicked":
            return
    raise AssertionError(
        "POST /funnel/upgrade-click missing track('upgrade_clicked', ...)"
    )


def test_upgrade_click_is_rate_limited() -> None:
    """A stuck button or a console-spamming user must not be able to
    pollute the funnel without rate-limit pressure. Asserts the handler
    calls ``rate_limit.check_keyed("upgrade_click", ...)``.
    """
    tree = ast.parse(_FUNNEL_PY.read_text(encoding="utf-8"))
    fn = _find_function(tree, "upgrade_click")
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_check_keyed = (
            (isinstance(func, ast.Attribute) and func.attr == "check_keyed")
            or (isinstance(func, ast.Name) and func.id == "check_keyed")
        )
        if not is_check_keyed or not node.args:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and first.value == "upgrade_click":
            return
    raise AssertionError(
        "POST /funnel/upgrade-click missing rate_limit.check_keyed('upgrade_click', ...)"
    )


def test_funnel_router_registered_in_main() -> None:
    """The router itself is useless if main.py doesn't include it."""
    main_py = (
        Path(__file__).resolve().parents[2] / "app" / "main.py"
    ).read_text(encoding="utf-8")
    assert "from app.api.funnel import router as funnel_router" in main_py, (
        "funnel_router import missing in main.py"
    )
    assert "app.include_router(funnel_router" in main_py, (
        "funnel_router never include_router'd in main.py"
    )
