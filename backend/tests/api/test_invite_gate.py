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
    """A4 shape: /auth/request consults `invites_required`, only PEEKS at the
    code (no redemption before mailbox proof), and never answers with an
    invite error — the refusal goes by email so the response can't be used
    to tell which addresses have accounts."""
    fn = _find_function(_AUTH_TREE, "request_magic_link")
    consts = {
        n.value for n in ast.walk(fn)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }
    attrs = {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
    names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}

    assert "invites_required" in attrs, "gate must consult cfg.invites_required"
    assert "peek" in attrs, "gate must check the code with invites.peek()"
    assert "claim" not in attrs, "the code is redeemed at /auth/verify, not at request"
    assert "send_invite_required" in attrs, "a refused sign-up is explained by email"
    assert "HTTPException" not in names, "no error response may depend on the address"
    assert "invite_required" in consts and "invite_invalid" in consts  # audit reasons


def test_verify_redeems_the_pending_invite() -> None:
    fn = _find_function(_AUTH_TREE, "verify_magic_link")
    attrs = {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
    assert "claim_by_id" in attrs
    assert "invite_code_id" in attrs


def test_request_ignores_language_for_existing_accounts() -> None:
    """An unauthenticated request must not change a stranger's settings."""
    fn = _find_function(_AUTH_TREE, "request_magic_link")
    for node in ast.walk(fn):
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                assert not (
                    isinstance(t, ast.Attribute)
                    and t.attr in {"interface_language", "cv_language"}
                ), "request_magic_link writes a language field on an existing account"


def test_request_body_accepts_optional_invite_code() -> None:
    assert RequestBody(email="a@b.com").invite_code is None
    assert RequestBody(email="a@b.com", invite_code="abc123").invite_code == "abc123"


def test_request_body_invite_code_is_length_capped() -> None:
    with pytest.raises(ValidationError):
        RequestBody(email="a@b.com", invite_code="x" * 129)
