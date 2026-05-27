"""Static guard on the B18 funnel-event wiring.

Each of the five backend choke points where a funnel event is emitted
must contain a ``track("<event_name>", ...)`` call in its handler body.
AST-parses the source files and walks the function definitions; asserts
at least one matching call per handler.

Catches the regression class where a future PR refactors one of these
endpoints and silently drops the ``analytics.track`` call. The test fails
loudly the moment the call disappears.

Same primitive as ``test_rate_limit_wiring.py``: AST-only, no DB / no
app boot required.

The ``signup`` event already fires from ``api/auth.py::verify_magic_link``
prior to this ship — guarded by ``test_funnel_signup_event_wiring``
below so a future refactor of the magic-link verify can't silently drop
the funnel side of it either.

``job_tailored`` already fires from ``api/jobs.py::tailor`` prior to
this ship — same neighbour-guard.

``upgrade_click`` fires from the new ``api/funnel.py::upgrade_click``
endpoint; covered by ``test_funnel_endpoint.py``.
"""
from __future__ import annotations

import ast
from pathlib import Path

_API_ROOT = Path(__file__).resolve().parents[2] / "app" / "api"
_SERVICES_ROOT = Path(__file__).resolve().parents[2] / "app" / "services"


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _has_track_call(fn: ast.AST, event_name: str) -> bool:
    """True iff the function (or any nested scope) contains a call shaped
    like ``track("<event_name>", ...)``.

    Matches both ``from app.services.analytics import track`` (bare Name)
    and ``analytics.track(...)`` (Attribute) call shapes — the codebase
    uses both styles depending on whether the import lives at module top
    or is delayed inside the function body.
    """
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
        if isinstance(first, ast.Constant) and first.value == event_name:
            return True
    return False


def test_onboarding_complete_event_wired_in_update_intent() -> None:
    src = (_API_ROOT / "accounts.py").read_text(encoding="utf-8")
    fn = _find_function(ast.parse(src), "update_intent")
    assert _has_track_call(fn, "onboarding_completed"), (
        "PATCH /accounts/me/intent missing track('onboarding_completed', ...)"
    )


def test_coach_session_started_event_wired_in_create_session() -> None:
    src = (_API_ROOT / "coach.py").read_text(encoding="utf-8")
    fn = _find_function(ast.parse(src), "create_session")
    assert _has_track_call(fn, "coach_session_started"), (
        "POST /coach/sessions missing track('coach_session_started', ...)"
    )


def test_coach_synthesis_completed_event_wired_in_synthesize_session() -> None:
    src = (_API_ROOT / "coach.py").read_text(encoding="utf-8")
    fn = _find_function(ast.parse(src), "synthesize_session")
    assert _has_track_call(fn, "coach_synthesis_completed"), (
        "POST /coach/sessions/{id}/synthesize missing track('coach_synthesis_completed', ...)"
    )


def test_quota_exceeded_event_wired_in_atomic_increment_counter() -> None:
    src = (_SERVICES_ROOT / "quotas.py").read_text(encoding="utf-8")
    fn = _find_function(ast.parse(src), "_atomic_increment_counter")
    assert _has_track_call(fn, "quota_exceeded"), (
        "quotas._atomic_increment_counter missing track('quota_exceeded', ...)"
    )


def test_funnel_signup_event_wiring() -> None:
    """Neighbour-guard. The signup-vs-login event distinction in
    verify_magic_link is wired by passing a variable (``event``) to the
    track call, not a string literal, so the constant-arg check above
    can't match it. Instead, assert the function carries a track call
    AND a "signup_completed" literal somewhere in its body — the
    cheapest possible guard against a future refactor renaming the
    constant. ``signup_completed`` is the canonical event name; see
    ``services/funnel.py::FUNNEL_EVENTS``.
    """
    src = (_API_ROOT / "auth.py").read_text(encoding="utf-8")
    fn = _find_function(ast.parse(src), "verify_magic_link")
    has_signup_literal = any(
        isinstance(n, ast.Constant) and n.value == "signup_completed"
        for n in ast.walk(fn)
    )
    has_track_call = any(
        isinstance(n, ast.Call)
        and (
            (isinstance(n.func, ast.Name) and n.func.id == "track")
            or (isinstance(n.func, ast.Attribute) and n.func.attr == "track")
        )
        for n in ast.walk(fn)
    )
    assert has_signup_literal and has_track_call, (
        "verify_magic_link lost its signup-vs-login track('signup_completed', ...) wiring"
    )


def test_funnel_job_tailored_event_wiring() -> None:
    """Neighbour-guard. job_tailored already fires from the tailoring
    endpoint pre-B18; the admin Funnel page derives "first_tailored_cv"
    from MIN(created_at) of these rows. A future refactor that drops the
    track call would silently zero out the funnel's most useful row."""
    src = (_API_ROOT / "jobs.py").read_text(encoding="utf-8")
    fn = _find_function(ast.parse(src), "tailor")
    assert _has_track_call(fn, "job_tailored"), (
        "POST /jobs/{id}/tailor lost its track('job_tailored', ...) wiring"
    )
