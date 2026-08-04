"""Guards on Task 0.1 (prompt-audit remediation, 2026-08-04): distress
outranks scope in `send_message` (`POST /coach/sessions/{id}/message`).

Before this fix, the topic classifier ran unconditionally and could raise
the 422 `off_topic` refusal for a message that was ALSO distressed — the
crisis handoff in `coach_turn_stream` never got a chance to run. The fix
gates the topic gate behind `not coach_agent._detect_distress(...)`: a
distressed message skips scope-checking entirely and falls through to the
stream path, whose own `_detect_distress` call emits the localized crisis
message.

AST wiring test, shape of `test_coach_tone_wiring.py` / the second layer of
`test_coach_commitments.py` / `test_coach_session_list.py` — this suite's
house style for `api/coach.py` invariants. No live TestClient, no DB, no
app boot: there is no `client`/`coach_session` fixture anywhere in this
test suite (confirmed by search), `send_message` is a real streaming
SSE endpoint (`POST /sessions/{id}/message`, not `/turn`), and
`CoachSession`/`AgentRefusal` use Postgres-only column types (`PG_UUID`,
`JSONB`) that don't exist on the SQLite unit-test DB — see
`test_admin_health_pg.py`'s docstring for the same constraint on
`admin_health`. A structural check on the reordering is the precise,
low-maintenance way to pin this invariant without dragging in rate
limiting, analytics, and Postgres-only models that have nothing to do
with the ordering fix.
"""
from __future__ import annotations

import ast
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_COACH_API_PY = _BACKEND / "app" / "api" / "coach.py"
_COACH_API_TREE = ast.parse(_COACH_API_PY.read_text(encoding="utf-8"))


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _is_detect_distress_call(node: ast.AST) -> bool:
    """True for a Call node whose callee resolves to `..._detect_distress`,
    matching either `_detect_distress(...)` or `coach_agent._detect_distress(...)`
    (or any other module-qualified access)."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == "_detect_distress"
    if isinstance(func, ast.Attribute):
        return func.attr == "_detect_distress"
    return False


def _is_classify_call(node: ast.AST) -> bool:
    """True for a Call node matching `topic_classifier.classify(...)`."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (
        isinstance(func, ast.Attribute)
        and func.attr == "classify"
        and isinstance(func.value, ast.Name)
        and func.value.id == "topic_classifier"
    )


def _distress_guard_ifs(fn: ast.AST) -> list[ast.If]:
    """Every `If` node in `fn` whose test is `not <...>_detect_distress(...)`."""
    guards = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            if _is_detect_distress_call(test.operand):
                guards.append(node)
    return guards


def test_distress_is_checked_before_topic_classifier_runs() -> None:
    """`_detect_distress` must be called, and its result checked, before
    `topic_classifier.classify` is ever reached — as a plain ordering
    fact (earlier line) AND as a structural fact (classify() nested
    inside the `not _detect_distress(...)` guard). Either alone could be
    coincidental; both together pin the actual control flow."""
    fn = _find_function(_COACH_API_TREE, "send_message")

    distress_call = next(
        (node for node in ast.walk(fn) if _is_detect_distress_call(node)), None
    )
    assert distress_call is not None, (
        "send_message no longer calls `_detect_distress` — the ordering fix "
        "(distress outranks scope) has been removed."
    )

    classify_call = next(
        (node for node in ast.walk(fn) if _is_classify_call(node)), None
    )
    assert classify_call is not None, (
        "send_message no longer calls `topic_classifier.classify` — the "
        "off-topic gate has disappeared entirely."
    )

    assert distress_call.lineno < classify_call.lineno, (
        "_detect_distress must run BEFORE topic_classifier.classify — a "
        "distressed+off-topic message must not reach the topic gate."
    )

    guards = _distress_guard_ifs(fn)
    assert guards, (
        "send_message has no `if not ..._detect_distress(...):` guard — "
        "the topic gate is unconditional again, so a distressed message "
        "can still be scope-refused instead of reaching the crisis handoff."
    )
    assert any(
        any(_is_classify_call(n) for n in ast.walk(guard))
        for guard in guards
    ), (
        "topic_classifier.classify is not nested inside the "
        "`not _detect_distress(...)` guard — the topic gate must be "
        "skipped entirely (not just its refusal) when the message is "
        "distressed."
    )


def test_offtopic_refusal_is_unreachable_when_distressed() -> None:
    """The 422 `off_topic` HTTPException (and the `log_refusal` call that
    precedes it) must be nested inside the distress guard too — not just
    the classifier call — so a distressed message can architecturally
    never receive the scope refusal, regardless of the classifier verdict."""
    fn = _find_function(_COACH_API_TREE, "send_message")
    guards = _distress_guard_ifs(fn)
    assert guards, "no `not _detect_distress(...)` guard found in send_message"

    def _raises_off_topic_422(node: ast.AST) -> bool:
        if not isinstance(node, ast.Raise):
            return False
        exc = node.exc
        if not isinstance(exc, ast.Call):
            return False
        has_422 = any(
            kw.arg == "status_code"
            and isinstance(kw.value, ast.Constant)
            and kw.value.value == 422
            for kw in exc.keywords
        )
        has_off_topic_code = False
        for kw in exc.keywords:
            if kw.arg == "detail" and isinstance(kw.value, ast.Dict):
                for k, v in zip(kw.value.keys, kw.value.values):
                    if (
                        isinstance(k, ast.Constant)
                        and k.value == "code"
                        and isinstance(v, ast.Constant)
                        and v.value == "off_topic"
                    ):
                        has_off_topic_code = True
        return has_422 and has_off_topic_code

    def _calls_log_refusal_off_topic(node: ast.AST) -> bool:
        if not isinstance(node, ast.Call):
            return False
        func = node.func
        callee_name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        if callee_name != "log_refusal":
            return False
        return any(
            isinstance(arg, ast.Constant) and arg.value == "off_topic"
            for arg in node.args
        )

    raise_found = any(
        any(_raises_off_topic_422(n) for n in ast.walk(guard)) for guard in guards
    )
    assert raise_found, (
        "the 422 off_topic HTTPException is not nested inside the "
        "`not _detect_distress(...)` guard — a distressed+off-topic "
        "message could still be scope-refused."
    )

    log_refusal_found = any(
        any(_calls_log_refusal_off_topic(n) for n in ast.walk(guard)) for guard in guards
    )
    assert log_refusal_found, (
        "log_refusal(..., 'off_topic', ...) is not nested inside the "
        "`not _detect_distress(...)` guard — a distressed message would "
        "still get an off-topic refusal logged even though it never "
        "reaches the topic gate's raise."
    )
