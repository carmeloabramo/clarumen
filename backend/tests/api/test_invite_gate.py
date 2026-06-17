"""Guards for the /auth/request invite-code gate.

(1) An AST guard that the gate wiring in `request_magic_link` isn't silently
dropped by a future refactor — same primitive as test_signup_simplified.py.
(2) Schema checks that RequestBody carries the optional, length-capped
`invite_code`.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.api.auth import RequestBody

_AUTH_PY = Path(__file__).resolve().parents[2] / "app" / "api" / "auth.py"
_AUTH_TREE = ast.parse(_AUTH_PY.read_text(encoding="utf-8"))


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def test_request_magic_link_wires_the_invite_gate() -> None:
    """The handler must read `invites_required`, call `invites.claim`, and
    raise the two structured error codes the frontend maps."""
    fn = _find_function(_AUTH_TREE, "request_magic_link")
    consts = {
        n.value for n in ast.walk(fn)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }
    attrs = {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}

    assert "invites_required" in attrs, "gate must consult cfg.invites_required"
    assert "claim" in attrs, "gate must call invites.claim()"
    assert "invite_required" in consts, "missing the invite_required error code"
    assert "invite_invalid" in consts, "missing the invite_invalid error code"


def test_request_body_accepts_optional_invite_code() -> None:
    assert RequestBody(email="a@b.com").invite_code is None
    assert RequestBody(email="a@b.com", invite_code="abc123").invite_code == "abc123"


def test_request_body_invite_code_is_length_capped() -> None:
    with pytest.raises(ValidationError):
        RequestBody(email="a@b.com", invite_code="x" * 129)
