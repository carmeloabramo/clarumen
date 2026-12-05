"""Standing (suspension) and spend gates, pinned against silent removal.

Same AST wiring-guard convention as test_paid_gating.py. Two directions:

* Endpoints that spend LLM budget must reject suspended accounts.
* Billing exit routes must NOT: a suspended (e.g. past-due) account still
  has to be able to fix its card, cancel, and use the statutory withdrawal
  function "at all times" (art. 6:230oa BW).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_API = Path(__file__).resolve().parents[2] / "app" / "api"
_STANDING = {"require_good_standing", "account_in_good_standing"}


def _function(path: Path, name: str) -> ast.FunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{path.name}: no function named {name!r}")


def _dependency_names(fn: ast.FunctionDef) -> set[str]:
    names: set[str] = set()
    for default in fn.args.defaults + [d for d in fn.args.kw_defaults if d]:
        if not (isinstance(default, ast.Call) and getattr(default.func, "id", "") == "Depends"):
            continue
        inner = default.args[0] if default.args else None
        if isinstance(inner, ast.Name):
            names.add(inner.id)
        elif isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name):
            names.add(inner.func.id)
    return names


def _calls_rate_limit_check(fn: ast.FunctionDef) -> bool:
    for node in ast.walk(fn):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "check"
            and getattr(node.func.value, "id", "") == "rate_limit"
        ):
            return True
    return False


LLM_ENDPOINTS = [
    ("career_base.py", "create_role"),
    ("career_base.py", "update_role"),
    ("mock_interview.py", "start_mock_interview"),
    ("mock_interview.py", "submit_answer"),
    ("accounts.py", "seed_from_cv"),
    ("accounts.py", "classify_intent"),
]


@pytest.mark.parametrize(("filename", "func"), LLM_ENDPOINTS)
def test_llm_endpoint_rejects_suspended_accounts(filename: str, func: str) -> None:
    deps = _dependency_names(_function(_API / filename, func))
    assert deps & _STANDING, f"{filename}::{func} spends LLM budget without a standing check"


@pytest.mark.parametrize("func", ["create_role", "update_role"])
def test_role_writes_are_rate_limited(func: str) -> None:
    # The role-summary restructurer bypasses call() budget accounting, so the
    # per-account rate limit is the only spend cap on these routes.
    assert _calls_rate_limit_check(_function(_API / "career_base.py", func))


@pytest.mark.parametrize("func", ["withdrawal_eligibility", "withdraw", "create_portal"])
def test_billing_exit_routes_stay_open_to_suspended_accounts(func: str) -> None:
    deps = _dependency_names(_function(_API / "billing.py", func))
    assert not deps & _STANDING, f"billing.py::{func} must not require good standing"
    assert "current_account" in deps
