"""Static guards on the B22 negotiation-context wiring.

Adding a coach context (`negotiation`, migration 0104) requires five
atomic edits that must stay in sync, or sessions break in subtle ways:

1. ``api/coach.py::_ALLOWED_CONTEXTS`` — else POST /coach/sessions 422s
   for context='negotiation'.
2. ``api/coach.py::_ALLOWED_SYNTHESIS_KINDS`` — else the latest-closed
   GET filter drops negotiation syntheses.
3. ``api/coach.py::_SYNTHESIS_KIND_FALLBACK`` — else a synthesis whose
   JSON lacks "kind" gets mislabelled 'directions'.
4. ``agents/coach.py::_CONTEXT_ADDENDUM_KIND`` — else no addendum block
   is appended and the coach behaves like the generic context.
5. ``agents/coach.py::_SYNTHESIS_KIND_BY_CONTEXT`` — else synthesis
   routes to the find-a-direction prompt, not the negotiation one.

Plus the extractor early-return must include 'negotiation' (no
field-level edits to apply, same as offer_decision).

AST-only so the test runs without an Anthropic SDK, DB, or app boot —
matches ``test_coach_tone_wiring.py``. Both modules are parsed once at
module load.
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
    """Return the RHS expression of a module-level ``name = ...``."""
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


def test_negotiation_in_api_allowlists() -> None:
    contexts = _const_set_members(_COACH_API_TREE, "_ALLOWED_CONTEXTS")
    assert "negotiation" in contexts, (
        "api/coach.py::_ALLOWED_CONTEXTS missing 'negotiation' — "
        "POST /coach/sessions will reject the context."
    )
    kinds = _const_set_members(_COACH_API_TREE, "_ALLOWED_SYNTHESIS_KINDS")
    assert "negotiation" in kinds, (
        "api/coach.py::_ALLOWED_SYNTHESIS_KINDS missing 'negotiation' — "
        "the latest-closed-synthesis GET filter will drop it."
    )


def test_negotiation_synthesis_kind_fallback() -> None:
    fallback = _const_dict(_COACH_API_TREE, "_SYNTHESIS_KIND_FALLBACK")
    assert fallback.get("negotiation") == "negotiation", (
        "api/coach.py::_SYNTHESIS_KIND_FALLBACK['negotiation'] must be "
        "'negotiation' — a synthesis without an explicit kind would be "
        "mislabelled 'directions' and rendered with the wrong view."
    )


def test_negotiation_agent_dispatch_tables() -> None:
    addendum = _const_dict(_COACH_AGENT_TREE, "_CONTEXT_ADDENDUM_KIND")
    assert addendum.get("negotiation") == "coach_negotiation_addendum", (
        "agents/coach.py::_CONTEXT_ADDENDUM_KIND['negotiation'] must map "
        "to 'coach_negotiation_addendum' (seeded in migration 0104)."
    )
    synthesis = _const_dict(_COACH_AGENT_TREE, "_SYNTHESIS_KIND_BY_CONTEXT")
    assert synthesis.get("negotiation") == "coach_negotiation_synthesis", (
        "agents/coach.py::_SYNTHESIS_KIND_BY_CONTEXT['negotiation'] must "
        "map to 'coach_negotiation_synthesis' (seeded in migration 0104)."
    )


def test_negotiation_excluded_from_extraction() -> None:
    """The extractor early-return must cover 'negotiation' — a salary
    negotiation produces no field-level achievement/role-bullet edits,
    same as offer_decision. Walk for a comparison that tests
    ``session.context`` membership against a tuple containing both.
    """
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
            if {"offer_decision", "negotiation"} <= members:
                return
    raise AssertionError(
        "api/coach.py extractor no longer excludes 'negotiation' from "
        "extraction — a negotiation session would try to apply field "
        "edits it never produces."
    )
