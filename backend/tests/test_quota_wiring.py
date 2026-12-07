"""Static guards on the free-tier quota wiring.

``services/quotas.py`` shipped fully built and fully tested in migration
`0092`, and was then called by **nothing** for months — the four monthly
counters sat permanently at 0 and the free tier was effectively unlimited on
everything except mock interviews. The unit tests in
``tests/services/test_quotas.py`` cover the helper's own behaviour and passed
throughout, because a correct-but-unreferenced function is still correct.

So the failure mode this file guards is *disconnection*, not logic: an
endpoint quietly losing its ``reserve_quota`` call, or claiming the wrong
``QuotaKind``, would leave every unit test green while the paywall silently
stops existing. That is exactly what happened once already.

Each quota kind maps to a billable action. The allowances are lifetime since
migration 0197; defaults live in ``quotas._FREE_LIMITS`` and admins override
them in Admin -> Settings:

* ``jobs``            → ``POST /jobs``
* ``apps``            → ``POST /jobs/{id}/tailor``
* ``coach_sessions``  → ``POST /coach/sessions/{id}/synthesize``
* ``cv_uploads``      → ``POST /career-base/import/{file,text}``
* ``coach_turns``     → ``POST /coach/sessions/{id}/message``
* ``mock_interviews`` → ``POST /jobs/{id}/mock-interview/start``

Note ``coach_sessions`` meters **synthesis**, not session creation, otherwise
a free user opens N sessions and extracts N syntheses.

AST-only, so it runs with no DB, no app boot and no Anthropic SDK — matching
``test_coach_role_fit_wiring.py``.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

_API = Path(__file__).resolve().parents[1] / "app" / "api"

# (module, enclosing function, expected QuotaKind)
_EXPECTED: list[tuple[str, str, str]] = [
    ("jobs.py", "create_job", "jobs"),
    ("jobs.py", "tailor", "apps"),
    ("coach.py", "synthesize_session", "coach_sessions"),
    ("career_base.py", "import_from_file", "cv_uploads"),
    ("career_base.py", "import_from_text", "cv_uploads"),
    # Free coach conversation, metered for the first time in 0197 — the
    # quota previously sat on synthesis, not on messages.
    ("coach.py", "send_message", "coach_turns"),
    # Was a hard-coded constant in mock_interview.py; a quota kind since the
    # limit became admin-editable.
    ("mock_interview.py", "start_mock_interview", "mock_interviews"),
]

_TREES: dict[str, ast.Module] = {
    name: ast.parse((_API / name).read_text(encoding="utf-8"))
    for name in {module for module, _, _ in _EXPECTED}
}


def _function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found — was it renamed?")


def _reserve_calls(fn: ast.AST) -> list[ast.Call]:
    """Every ``reserve_quota(...)`` call lexically inside ``fn``."""
    return [
        n
        for n in ast.walk(fn)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "reserve_quota"
    ]


@pytest.mark.parametrize(("module", "func", "kind"), _EXPECTED)
def test_endpoint_reserves_its_quota(module: str, func: str, kind: str) -> None:
    """Each metered endpoint claims exactly one unit of the right kind."""
    fn = _function(_TREES[module], func)
    calls = _reserve_calls(fn)
    assert calls, (
        f"{module}::{func} no longer calls reserve_quota — the free-tier "
        f"paywall for '{kind}' is gone. See docs/14-pricing.md."
    )
    assert len(calls) == 1, f"{module}::{func} claims quota {len(calls)}x; expected once"

    # third positional arg is the QuotaKind literal
    call = calls[0]
    assert len(call.args) >= 3, f"{module}::{func}: reserve_quota called with too few args"
    literal = call.args[2]
    assert isinstance(literal, ast.Constant), (
        f"{module}::{func}: QuotaKind must be a literal so this guard can read it"
    )
    assert literal.value == kind, (
        f"{module}::{func} meters '{literal.value}', expected '{kind}'"
    )


@pytest.mark.parametrize(("module", "func", "kind"), _EXPECTED)
def test_quota_exceeded_is_translated_to_402(module: str, func: str, kind: str) -> None:
    """QuotaExceeded must not escape as a 500.

    ``quotas.py`` is deliberately framework-free, so the API layer owns the
    translation to ``HTTPException(402)``. Without it a free user hitting the
    wall sees a server error instead of an upgrade prompt.
    """
    fn = _function(_TREES[module], func)
    handlers = [
        h
        for n in ast.walk(fn)
        if isinstance(n, ast.Try)
        for h in n.handlers
        if isinstance(h.type, ast.Name) and h.type.id == "QuotaExceeded"
    ]
    assert handlers, f"{module}::{func} does not catch QuotaExceeded"

    raised = [
        n
        for h in handlers
        for n in ast.walk(h)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "HTTPException"
    ]
    assert raised, f"{module}::{func} catches QuotaExceeded but raises no HTTPException"
    codes = [
        kw.value.value
        for call in raised
        for kw in call.keywords
        if kw.arg == "status_code" and isinstance(kw.value, ast.Constant)
    ]
    assert 402 in codes, f"{module}::{func} translates QuotaExceeded to {codes}, expected 402"


def test_every_quota_kind_is_metered_somewhere() -> None:
    """No QuotaKind may exist without an endpoint claiming it.

    Catches the reverse drift: adding a kind to ``_FREE_LIMITS`` and never
    wiring it, which is how the original gap looked.
    """
    quotas_py = Path(__file__).resolve().parents[1] / "app" / "services" / "quotas.py"
    tree = ast.parse(quotas_py.read_text(encoding="utf-8"))
    declared: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == "_FREE_LIMITS" and isinstance(node.value, ast.Dict):
                declared = {
                    k.value for k in node.value.keys if isinstance(k, ast.Constant)
                }
    assert declared, "_FREE_LIMITS not found or not a literal dict"
    assert declared == {kind for _, _, kind in _EXPECTED}, (
        f"quota kinds declared in _FREE_LIMITS ({sorted(declared)}) do not match the "
        f"kinds actually metered ({sorted({k for _, _, k in _EXPECTED})}). Either an "
        f"endpoint lost its gate, or a new kind was added without wiring one."
    )
