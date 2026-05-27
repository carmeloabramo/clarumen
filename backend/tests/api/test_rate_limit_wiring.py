"""Static guard on the heavy-LLM rate-limit wiring (Bucket B B6).

The four heavy-LLM endpoints must call
``rate_limit.check_keyed("heavy_llm", ...)`` somewhere in their handler
body. AST-parses the source files and walks the function definitions;
asserts at least one matching call per handler.

Catches the regression class where a future PR refactors one of these
endpoints and silently drops the rate-limit wrapper. The test fails
loudly the moment the call disappears.

Same primitive as ``test_auth_sessions.py`` / ``test_cors_config.py`` —
AST-only so it runs anywhere ``ast.parse`` runs, no DB / no app boot
required.
"""
from __future__ import annotations

import ast
from pathlib import Path

_API_ROOT = Path(__file__).resolve().parents[2] / "app" / "api"

# Endpoint identifier → (source file, handler function name).
_ENDPOINTS: dict[str, tuple[str, str]] = {
    "POST /jobs/{id}/assess": ("jobs.py", "assess"),
    "POST /coach/sessions/{id}/message": ("coach.py", "send_message"),
    "POST /accounts/me/seed-from-cv": ("accounts.py", "seed_from_cv"),
    "POST /accounts/me/classify-intent": ("accounts.py", "classify_intent"),
}


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _has_heavy_llm_check_keyed(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """True iff the function body contains a call shaped like
    ``rate_limit.check_keyed("heavy_llm", ...)``.

    Walks every Call node inside the function and matches on:
    - func is an Attribute named ``check_keyed`` on an object named
      ``rate_limit`` (handles both ``from app.services import rate_limit``
      and ``from app.services.rate_limit import check_keyed`` — the latter
      would surface as a bare ``Name`` instead, which we also accept).
    - The first positional arg is the literal string ``"heavy_llm"``.
    """
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_check_keyed = (
            (isinstance(func, ast.Attribute) and func.attr == "check_keyed")
            or (isinstance(func, ast.Name) and func.id == "check_keyed")
        )
        if not is_check_keyed:
            continue
        if not node.args:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and first.value == "heavy_llm":
            return True
    return False


def test_assess_endpoint_wraps_heavy_llm() -> None:
    src = (_API_ROOT / "jobs.py").read_text(encoding="utf-8")
    fn = _find_function(ast.parse(src), "assess")
    assert _has_heavy_llm_check_keyed(fn), (
        "POST /jobs/{id}/assess missing rate_limit.check_keyed('heavy_llm', ...)"
    )


def test_coach_message_endpoint_wraps_heavy_llm() -> None:
    src = (_API_ROOT / "coach.py").read_text(encoding="utf-8")
    fn = _find_function(ast.parse(src), "send_message")
    assert _has_heavy_llm_check_keyed(fn), (
        "POST /coach/sessions/{id}/message missing rate_limit.check_keyed('heavy_llm', ...)"
    )


def test_seed_from_cv_endpoint_wraps_heavy_llm() -> None:
    src = (_API_ROOT / "accounts.py").read_text(encoding="utf-8")
    fn = _find_function(ast.parse(src), "seed_from_cv")
    assert _has_heavy_llm_check_keyed(fn), (
        "POST /accounts/me/seed-from-cv missing rate_limit.check_keyed('heavy_llm', ...)"
    )


def test_classify_intent_endpoint_wraps_heavy_llm() -> None:
    src = (_API_ROOT / "accounts.py").read_text(encoding="utf-8")
    fn = _find_function(ast.parse(src), "classify_intent")
    assert _has_heavy_llm_check_keyed(fn), (
        "POST /accounts/me/classify-intent missing rate_limit.check_keyed('heavy_llm', ...)"
    )
