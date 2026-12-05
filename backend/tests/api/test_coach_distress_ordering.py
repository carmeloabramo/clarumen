"""Guards on Task 0.1 (prompt-audit remediation, 2026-08-04): distress
outranks scope in `send_message` (`POST /coach/sessions/{id}/message`).

Before this fix, the topic classifier ran unconditionally and could raise
the 422 `off_topic` refusal for a message that was ALSO distressed — the
crisis handoff in `coach_turn_stream` never got a chance to run. The fix
classifies distress once — `distressed = coach_agent._detect_distress(db,
msgs)` — and gates the topic gate behind `not distressed`: a distressed
message skips scope-checking entirely and falls through to the stream
path. Fix round 1 (2026-08-04 review) threads that same verdict into
`coach_turn_stream(..., distress=distressed)` so the stream path no
longer re-runs `_detect_distress` on the same messages a second time.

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


def _is_coach_turn_stream_call(node: ast.AST) -> bool:
    """True for a Call node matching `coach_agent.coach_turn_stream(...)`
    (or any other module-qualified access to `coach_turn_stream`)."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == "coach_turn_stream"
    if isinstance(func, ast.Attribute):
        return func.attr == "coach_turn_stream"
    return False


def _distress_verdict_names(fn: ast.AST) -> set[str]:
    """Names of local variables assigned directly from a `_detect_distress(...)`
    call, e.g. `distressed = coach_agent._detect_distress(db, msgs)`. The
    single-classification-per-turn fix (Fix round 1) computes the verdict
    once into a variable and threads it into the guard + `coach_turn_stream`,
    rather than calling `_detect_distress` again inside the guard test."""
    names: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and _is_detect_distress_call(node.value):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
    return names


def _distress_guard_ifs(fn: ast.AST) -> list[ast.If]:
    """Every `If` node in `fn` whose test is `not <...>_detect_distress(...)`,
    or `not <name>` where `<name>` is a local variable assigned directly from
    such a call (see `_distress_verdict_names`)."""
    verdict_names = _distress_verdict_names(fn)
    guards = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            operand = test.operand
            if _is_detect_distress_call(operand):
                guards.append(node)
            elif isinstance(operand, ast.Name) and operand.id in verdict_names:
                guards.append(node)
    return guards


def _is_result_call(node: ast.AST) -> bool:
    """True for `<something>.result()` — reading a future's value."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "result"
    )


def test_distress_is_checked_before_topic_verdict_is_used() -> None:
    """Since 2026-12-05 the topic classifier runs IN PARALLEL with the distress
    check (each is a Haiku call of up to ~15 s). What must still hold: the
    distress verdict is computed in send_message, and the topic verdict is
    only ever READ inside the `not distressed` guard, so a distressed message
    can never be scope-refused whatever the classifier returned."""
    fn = _find_function(_COACH_API_TREE, "send_message")

    assert any(_is_detect_distress_call(n) for n in ast.walk(fn)), (
        "send_message no longer calls `_detect_distress` — the ordering fix "
        "(distress outranks scope) has been removed."
    )
    assert _distress_verdict_names(fn), (
        "the distress verdict is no longer assigned to a local variable in "
        "send_message, so it can't gate the topic verdict."
    )
    assert any(_is_classify_call(n) for n in ast.walk(fn)), (
        "send_message no longer calls `topic_classifier.classify` — the "
        "off-topic gate has disappeared entirely."
    )

    guards = _distress_guard_ifs(fn)
    assert guards, (
        "send_message has no `if not <distress verdict>:` guard — the topic "
        "gate is unconditional again."
    )
    result_reads = [n for n in ast.walk(fn) if _is_result_call(n)]
    assert result_reads, "the topic verdict is no longer read from its future"
    guarded = {id(n) for guard in guards for n in ast.walk(guard)}
    assert all(id(n) in guarded for n in result_reads), (
        "the topic verdict (`.result()`) is read outside the `not distressed` "
        "guard — a distressed message could be scope-refused."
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
                for k, v in zip(kw.value.keys, kw.value.values, strict=True):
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


def test_coach_turn_stream_call_passes_distress_kwarg() -> None:
    """Fix round 1 (2026-08-04 review): `send_message` must classify distress
    exactly once and thread the verdict into `coach_turn_stream` via a
    `distress=` keyword argument — otherwise the stream path silently
    re-runs `_detect_distress` on the same messages, doubling the Haiku
    call on every turn."""
    fn = _find_function(_COACH_API_TREE, "send_message")
    call = next(
        (node for node in ast.walk(fn) if _is_coach_turn_stream_call(node)), None
    )
    assert call is not None, "send_message no longer calls coach_turn_stream"

    kwarg_names = {kw.arg for kw in call.keywords}
    assert "distress" in kwarg_names, (
        "the coach_turn_stream(...) call in send_message is missing a "
        "`distress=` keyword argument — the precomputed verdict must be "
        "threaded through instead of letting the stream path re-classify."
    )

    # Tighten: the kwarg value must be an ast.Name (a variable) whose id
    # is one of the precomputed verdict names — e.g., distress=distressed
    # (good) not distress=_detect_distress(...) (bad, re-classifies).
    distress_kw = next(kw for kw in call.keywords if kw.arg == "distress")
    verdict_names = _distress_verdict_names(fn)
    assert isinstance(distress_kw.value, ast.Name), (
        "the distress= kwarg value must be a variable name, not a "
        "function call or expression — passing a fresh _detect_distress(...) "
        "call would resurrect the doubled-classification bug."
    )
    assert distress_kw.value.id in verdict_names, (
        f"the distress= kwarg value ({distress_kw.value.id}) must be one of "
        f"the precomputed verdict names {verdict_names} — anything else "
        "means the verdict was computed elsewhere, not threaded from send_message."
    )
