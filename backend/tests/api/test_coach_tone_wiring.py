"""Static guards on the B25 coach-tone wiring.

Three invariants matter for tone control to remain effective:

1. ``coach.send_message`` must read ``session.tone`` and pass it into
   ``coach_turn_stream`` — otherwise the UI selector writes to the DB
   but the LLM never sees the directive block.
2. ``coach._build_system`` must accept a ``tone`` keyword and, when
   set, append a block referencing ``_TONE_DIRECTIVES`` — otherwise
   the directive is silently dropped at prompt-assembly time.
3. The PATCH endpoint ``set_session_tone`` must exist with a
   ``ToneIn`` body — otherwise the frontend selector 404s.

AST-only so the test runs without an Anthropic SDK, DB, or app boot —
matches the shape of ``test_funnel_wiring.py`` and
``test_rate_limit_wiring.py``. ``auth.py`` and the coach modules are
parsed once at module load (see ``_AUTH_TREE`` / ``_COACH_API_TREE`` /
``_COACH_AGENT_TREE``) so each test reads from a shared parse.
"""
from __future__ import annotations

import ast
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_COACH_API_PY = _BACKEND / "app" / "api" / "coach.py"
_COACH_AGENT_PY = _BACKEND / "app" / "agents" / "coach.py"

_COACH_API_TREE = ast.parse(_COACH_API_PY.read_text(encoding="utf-8"))
_COACH_AGENT_TREE = ast.parse(_COACH_AGENT_PY.read_text(encoding="utf-8"))


def _find_function(
    tree: ast.Module, name: str
) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def test_send_message_threads_tone_into_coach_turn_stream() -> None:
    """`send_message` must pass `tone=session_tone` (or equivalent) into
    `coach_turn_stream`. AST-walks every keyword argument to a call
    whose callable name resolves to `coach_turn_stream` and asserts
    at least one is the `tone` keyword.

    Note: the actual `coach_turn_stream(...)` call lives inside a
    nested `async def event_generator()` declared inside
    `send_message` (`api/coach.py:297`). ``ast.walk`` descends into
    nested function definitions, so the walk reaches the call
    directly — no manual recursion into the inner function needed.
    """
    fn = _find_function(_COACH_API_TREE, "send_message")
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        # Match either `coach_turn_stream(...)` or `coach_agent.coach_turn_stream(...)`.
        func = node.func
        callee_name: str | None = None
        if isinstance(func, ast.Name):
            callee_name = func.id
        elif isinstance(func, ast.Attribute):
            callee_name = func.attr
        if callee_name != "coach_turn_stream":
            continue
        tone_kw = next(
            (kw for kw in node.keywords if kw.arg == "tone"),
            None,
        )
        if tone_kw is not None:
            return
    raise AssertionError(
        "api/coach.py::send_message no longer threads `tone=` into "
        "coach_turn_stream — the per-session tone preference will not "
        "reach the LLM."
    )


def test_build_system_accepts_tone_and_uses_tone_directives() -> None:
    """`_build_system` must declare a `tone` parameter and reference
    `_TONE_DIRECTIVES` somewhere in its body. The exact append shape
    is intentionally not pinned (it may evolve), but losing either the
    parameter or the dict lookup is a regression.
    """
    fn = _find_function(_COACH_AGENT_TREE, "_build_system")
    param_names = {a.arg for a in fn.args.args} | {a.arg for a in fn.args.kwonlyargs}
    assert "tone" in param_names, (
        "agents/coach.py::_build_system is missing the `tone` parameter — "
        "the B25 directive cannot be injected without it."
    )
    references_dict = any(
        isinstance(node, ast.Name) and node.id == "_TONE_DIRECTIVES"
        for node in ast.walk(fn)
    )
    assert references_dict, (
        "agents/coach.py::_build_system no longer references "
        "_TONE_DIRECTIVES — tone selection has no effect on the prompt."
    )


def test_set_session_tone_endpoint_exists_and_persists_tone() -> None:
    """The `set_session_tone` PATCH handler must exist and assign to
    `session.tone`. Catches the regression class where a future refactor
    renames the handler or drops the persist.
    """
    fn = _find_function(_COACH_API_TREE, "set_session_tone")
    # Look for an assignment whose target is `session.tone`.
    for node in ast.walk(fn):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "session"
                and target.attr == "tone"
            ):
                return
    raise AssertionError(
        "api/coach.py::set_session_tone no longer writes session.tone — "
        "the PATCH endpoint exists but does not persist the new value."
    )
