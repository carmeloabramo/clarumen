"""Static guard on the CORS middleware configuration (Bucket B B5).

AST-only test — parses `app/main.py` rather than booting the FastAPI app.
The full app import requires `psycopg2` + `email-validator` which aren't
installed in every dev environment; this pattern (mirroring
`tests/test_auth_sessions.py`) lets the cors-config invariant be checked
anywhere `ast.parse` runs.

What this pins:
- `allow_methods` is the explicit verb list, NOT `["*"]`.
- `allow_headers` is the explicit header list, NOT `["*"]`.
- `expose_headers` includes `X-Request-ID` so the frontend can read the
  request id the backend sets on every response (the gap that motivated
  B5 in the first place).
- `allow_credentials=True` is preserved (cookie auth depends on it).

A future PR that "tidies up" the middleware kwargs by reverting to `*`
trips these tests immediately.
"""
from __future__ import annotations

import ast
from pathlib import Path

_MAIN_PY = (
    Path(__file__).resolve().parents[2] / "app" / "main.py"
)


def _find_cors_call() -> ast.Call:
    """Locate the `app.add_middleware(CORSMiddleware, ...)` call.

    Returns the AST Call node so individual tests can introspect its
    keyword args without re-parsing.
    """
    tree = ast.parse(_MAIN_PY.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        # `app.add_middleware(CORSMiddleware, ...)`: positional[0] is the
        # middleware class. Match on attribute name + first-arg name to
        # avoid false-matching other middleware registrations.
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_middleware"
            and node.args
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "CORSMiddleware"
        ):
            return node
    raise AssertionError("CORSMiddleware registration not found in app/main.py")


def _kwarg_list(call: ast.Call, name: str) -> list[str]:
    """Pull the literal list value of a keyword arg, raising if absent or
    not a list-of-strings."""
    for kw in call.keywords:
        if kw.arg != name:
            continue
        assert isinstance(kw.value, ast.List), f"{name} is not a list literal"
        out: list[str] = []
        for elt in kw.value.elts:
            assert isinstance(elt, ast.Constant) and isinstance(elt.value, str), (
                f"{name} contains a non-string element"
            )
            out.append(elt.value)
        return out
    raise AssertionError(f"keyword arg `{name}` not found on CORSMiddleware call")


def _kwarg_constant(call: ast.Call, name: str) -> object:
    for kw in call.keywords:
        if kw.arg == name:
            assert isinstance(kw.value, ast.Constant), f"{name} is not a constant"
            return kw.value.value
    raise AssertionError(f"keyword arg `{name}` not found on CORSMiddleware call")


def test_allow_methods_is_explicit_not_wildcard() -> None:
    methods = _kwarg_list(_find_cors_call(), "allow_methods")
    assert "*" not in methods, "allow_methods regressed to wildcard"
    # The set the survey confirmed is actually used across the routers.
    assert set(methods) >= {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}


def test_allow_headers_is_explicit_not_wildcard() -> None:
    headers = _kwarg_list(_find_cors_call(), "allow_headers")
    assert "*" not in headers, "allow_headers regressed to wildcard"
    assert "Content-Type" in headers


def test_expose_headers_includes_request_id() -> None:
    """The frontend needs to read X-Request-ID for support-handoff toasts.
    Browsers strip non-exposed response headers from JS reach, so
    `expose_headers` must include it explicitly."""
    exposed = _kwarg_list(_find_cors_call(), "expose_headers")
    assert "X-Request-ID" in exposed


def test_allow_credentials_preserved() -> None:
    """Cookie-based auth (`ja_session`) depends on credentialed CORS."""
    assert _kwarg_constant(_find_cors_call(), "allow_credentials") is True
