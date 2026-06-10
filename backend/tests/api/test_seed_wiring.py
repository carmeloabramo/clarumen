"""Static guard on where strategy-library seeding is wired (P1-5).

Seeding moved from ``request_magic_link`` to ``verify_magic_link``
(2026-06-10): the multi-row seed ran only on the new-email branch of the
UNauthenticated request endpoint, giving it a measurable latency split —
a registration-status oracle. Verify sits behind mailbox proof, so its
timing reveals nothing.

Two regression classes pinned here:
1. The seed call disappears entirely (new accounts land on home with no
   CV slots).
2. The seed call moves back to ``request_magic_link`` (the oracle
   reopens silently).

Same AST-only primitive as ``test_funnel_wiring.py`` — no DB, no app
boot.
"""
from __future__ import annotations

import ast
from pathlib import Path

_AUTH_SRC = (
    Path(__file__).resolve().parents[2] / "app" / "api" / "auth.py"
).read_text(encoding="utf-8")


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _calls_seed(fn: ast.AST) -> bool:
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if (isinstance(func, ast.Name) and func.id == "seed_account_defaults") or (
            isinstance(func, ast.Attribute) and func.attr == "seed_account_defaults"
        ):
            return True
    return False


def test_seeding_wired_in_verify_not_request() -> None:
    tree = ast.parse(_AUTH_SRC)
    assert _calls_seed(_find_function(tree, "verify_magic_link")), (
        "verify_magic_link missing seed_account_defaults — new accounts "
        "would land on home with no CV slots"
    )
    assert not _calls_seed(_find_function(tree, "request_magic_link")), (
        "seed_account_defaults is back in request_magic_link — this "
        "reopens the P1-5 registration timing oracle on an "
        "unauthenticated endpoint"
    )
