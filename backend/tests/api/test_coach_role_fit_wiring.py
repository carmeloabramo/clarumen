"""Static guards on the role_fit-context wiring (migration 0180).

Adding the role_fit coach context requires the same five atomic edits that
every coach context needs, kept in sync or sessions break subtly (mirrors
test_coach_negotiation_wiring.py):

1. ``api/coach.py::_ALLOWED_CONTEXTS`` — else POST /coach/sessions 422s
   for context='role_fit'.
2. ``api/coach.py::_ALLOWED_SYNTHESIS_KINDS`` — else the latest-closed
   GET filter drops role_fit syntheses.
3. ``api/coach.py::_SYNTHESIS_KIND_FALLBACK`` — else a synthesis whose
   JSON lacks "kind" gets mislabelled 'directions'.
4. ``agents/coach.py::_CONTEXT_ADDENDUM_KIND`` — else no addendum block
   is appended and the coach behaves like the generic context.
5. ``agents/coach.py::_SYNTHESIS_KIND_BY_CONTEXT`` — else synthesis
   routes to the find-a-direction prompt, not the role-fit one.

Plus the extractor early-return must include 'role_fit' (a role-fit
discernment synthesis produces no field-level achievement/role-bullet
edits, same as offer_decision/negotiation).

AST-only so the test runs without an Anthropic SDK, DB, or app boot —
matches test_coach_negotiation_wiring.py.
"""
from __future__ import annotations

import ast
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_COACH_API_PY = _BACKEND / "app" / "api" / "coach.py"
_COACH_AGENT_PY = _BACKEND / "app" / "agents" / "coach.py"

_COACH_API_TREE = ast.parse(_COACH_API_PY.read_text(encoding="utf-8"))
_COACH_AGENT_TREE = ast.parse(_COACH_AGENT_PY.read_text(encoding="utf-8"))


def _module_assign_value(tree: ast.Module, name: str) -> ast.expr:
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return node.value
    raise AssertionError(f"module-level assignment `{name}` not found")


def _const_set_members(tree: ast.Module, name: str) -> set[object]:
    value = _module_assign_value(tree, name)
    assert isinstance(value, ast.Set), f"`{name}` must be a set literal"
    return {e.value for e in value.elts if isinstance(e, ast.Constant)}


def _const_dict(tree: ast.Module, name: str) -> dict[object, object]:
    value = _module_assign_value(tree, name)
    assert isinstance(value, ast.Dict), f"`{name}` must be a dict literal"
    out: dict[object, object] = {}
    for k, v in zip(value.keys, value.values, strict=True):
        if isinstance(k, ast.Constant) and isinstance(v, ast.Constant):
            out[k.value] = v.value
    return out


def test_role_fit_in_api_allowlists() -> None:
    contexts = _const_set_members(_COACH_API_TREE, "_ALLOWED_CONTEXTS")
    assert "role_fit" in contexts, (
        "api/coach.py::_ALLOWED_CONTEXTS missing 'role_fit' — "
        "POST /coach/sessions will reject the context."
    )
    kinds = _const_set_members(_COACH_API_TREE, "_ALLOWED_SYNTHESIS_KINDS")
    assert "role_fit" in kinds, (
        "api/coach.py::_ALLOWED_SYNTHESIS_KINDS missing 'role_fit' — "
        "the latest-closed-synthesis GET filter will drop it."
    )


def test_role_fit_synthesis_kind_fallback() -> None:
    fallback = _const_dict(_COACH_API_TREE, "_SYNTHESIS_KIND_FALLBACK")
    assert fallback.get("role_fit") == "role_fit", (
        "api/coach.py::_SYNTHESIS_KIND_FALLBACK['role_fit'] must be "
        "'role_fit' — a synthesis without an explicit kind would be "
        "mislabelled 'directions' and rendered with the wrong view."
    )


def test_role_fit_agent_dispatch_tables() -> None:
    addendum = _const_dict(_COACH_AGENT_TREE, "_CONTEXT_ADDENDUM_KIND")
    assert addendum.get("role_fit") == "coach_role_fit_addendum", (
        "agents/coach.py::_CONTEXT_ADDENDUM_KIND['role_fit'] must map "
        "to 'coach_role_fit_addendum' (seeded in migration 0180)."
    )
    synthesis = _const_dict(_COACH_AGENT_TREE, "_SYNTHESIS_KIND_BY_CONTEXT")
    assert synthesis.get("role_fit") == "coach_role_fit_synthesis", (
        "agents/coach.py::_SYNTHESIS_KIND_BY_CONTEXT['role_fit'] must "
        "map to 'coach_role_fit_synthesis' (seeded in migration 0180)."
    )


def test_role_fit_excluded_from_extraction() -> None:
    """The extractor early-return must cover 'role_fit' — a role-fit
    discernment synthesis produces no field-level achievement/role-bullet
    edits, same as offer_decision/negotiation."""
    for node in ast.walk(_COACH_API_TREE):
        if not isinstance(node, ast.Compare):
            continue
        left = node.left
        is_context = (
            isinstance(left, ast.Attribute)
            and isinstance(left.value, ast.Name)
            and left.value.id == "session"
            and left.attr == "context"
        )
        if not is_context:
            continue
        for comparator in node.comparators:
            members = {
                e.value
                for e in getattr(comparator, "elts", [])
                if isinstance(e, ast.Constant)
            }
            if "role_fit" in members:
                return
    raise AssertionError(
        "api/coach.py extractor no longer excludes 'role_fit' from "
        "extraction — a role-fit session would try to apply field "
        "edits it never produces."
    )


def _literal_members(tree: ast.Module, name: str) -> set[object]:
    value = _module_assign_value(tree, name)
    assert isinstance(value, ast.Subscript), f"`{name}` must be a Literal[...] subscript"
    sl = value.slice
    # Literal["x"] (single arg) → slice is the Constant directly; with two or
    # more args → slice is a Tuple. Handle both so a one-element Literal works.
    elts = sl.elts if isinstance(sl, ast.Tuple) else [sl]
    return {e.value for e in elts if isinstance(e, ast.Constant)}


def _has_router_route(tree: ast.Module, method: str, path: str) -> bool:
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            func = dec.func if isinstance(dec, ast.Call) else None
            is_router_method = (
                isinstance(func, ast.Attribute)
                and func.attr == method
                and isinstance(func.value, ast.Name)
                and func.value.id == "router"
            )
            if not is_router_method:
                continue
            first = dec.args[0] if dec.args else None
            if isinstance(first, ast.Constant) and first.value == path:
                return True
    return False


def test_role_fit_in_synthesis_kind_literal() -> None:
    """The CoachSessionOut/LatestSynthesisOut response models type
    synthesis_kind as the SynthesisKind Literal. A synthesized role_fit
    session stores synthesis_kind='role_fit' (via _SYNTHESIS_KIND_FALLBACK),
    so the Literal must include it or model_validate raises and the
    synthesize done-frame (and GET by id) 500s. Kept in sync with
    _ALLOWED_SYNTHESIS_KINDS, which the static guard above does not enforce."""
    members = _literal_members(_COACH_API_TREE, "SynthesisKind")
    assert "role_fit" in members, (
        "api/coach.py::SynthesisKind Literal missing 'role_fit' — a "
        "synthesized role_fit session fails CoachSessionOut validation "
        "and the synthesize/GET response 500s."
    )


def test_get_session_by_id_route_registered() -> None:
    """The role_fit handoff pre-creates a session then loads it by id
    (RoleFitView.tsx, CoachChat initialSessionId). Without GET
    /sessions/{session_id} the load 404s and the user sees a raw
    'HTTP 404' error instead of the coach."""
    assert _has_router_route(_COACH_API_TREE, "get", "/sessions/{session_id}"), (
        "api/coach.py missing GET /sessions/{session_id} — the role_fit "
        "'Discuss with coach' handoff cannot load its seeded session."
    )
