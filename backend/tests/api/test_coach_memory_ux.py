"""AST wiring guards for the memory UX layer (plan Step 2, 2026-09-06).

House style (``test_coach_commitments.py``): pin the shape of the handlers
so the invariants cannot silently drop out of a refactor:

- the three write routes exist and are consent-gated;
- a text edit auto-pins (``pinned = True``) and is budget-checked;
- text paths pass ``injection_filter.scan``;
- ownership uses the ``account_id != aid → 404`` idiom;
- the three ORDER BY sites still read ``created_at`` then ``id`` — the
  memory block is a cached system block, and a reshuffle would bust the
  prompt cache on every coach turn.
"""

from __future__ import annotations

import ast
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_COACH_API_SRC = (_BACKEND / "app" / "api" / "coach.py").read_text(encoding="utf-8")
_COACH_API_TREE = ast.parse(_COACH_API_SRC)
_MEMORY_AGENT_SRC = (_BACKEND / "app" / "agents" / "coach_memory.py").read_text(encoding="utf-8")
_COACH_AGENT_SRC = (_BACKEND / "app" / "agents" / "coach.py").read_text(encoding="utf-8")


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _calls(fn: ast.AST, callee: str) -> bool:
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            f = node.func
            name = (
                f.id if isinstance(f, ast.Name)
                else (f.attr if isinstance(f, ast.Attribute) else None)
            )
            if name == callee:
                return True
    return False


def test_three_write_routes_exist_and_are_consent_gated() -> None:
    for name in ("update_memory_entry", "forget_memory_entry", "add_memory_entry"):
        fn = _find_function(_COACH_API_TREE, name)
        assert _calls(fn, "_require_coach_consent"), f"{name} must be Art. 9 gated"


def test_ownership_uses_the_404_idiom() -> None:
    fn = _find_function(_COACH_API_TREE, "_memory_entry_for")
    src = ast.unparse(fn)
    assert "account_id != aid" in src and "status_code=404" in src


def test_text_edit_auto_pins_and_is_budget_checked() -> None:
    fn = _find_function(_COACH_API_TREE, "update_memory_entry")
    src = ast.unparse(fn)
    assert "e.pinned = True" in src, "an edited entry must become the user's (pinned)"
    assert _calls(fn, "edit_fits_budget"), "a user edit must never push a layer over budget"
    assert "status_code=422" in src


def test_add_is_pinned_budget_checked_and_allows_core() -> None:
    fn = _find_function(_COACH_API_TREE, "add_memory_entry")
    src = ast.unparse(fn)
    assert "pinned=True" in src
    assert _calls(fn, "edit_fits_budget")
    assert "_CORE_CONTEXT" in src, "identity-level facts may target the core layer"


def test_text_paths_pass_the_injection_filter() -> None:
    for name in ("update_memory_entry", "add_memory_entry"):
        fn = _find_function(_COACH_API_TREE, name)
        assert _calls(fn, "_flag_memory_text"), f"{name} must filter user text"
    helper = _find_function(_COACH_API_TREE, "_flag_memory_text")
    assert _calls(helper, "scan") and _calls(helper, "flag")


def test_forget_is_a_hard_delete() -> None:
    fn = _find_function(_COACH_API_TREE, "forget_memory_entry")
    assert _calls(fn, "delete")


def test_order_by_sites_still_use_created_at_then_id() -> None:
    needle = ".order_by(CoachMemoryEntry.created_at, CoachMemoryEntry.id)"
    assert needle in _MEMORY_AGENT_SRC, "_load_entries ordering changed — cache-busting"
    assert needle in _COACH_API_SRC, "get_coach_memory ordering changed"
    assert "CoachMemoryEntry.created_at" in _COACH_AGENT_SRC, "_memory_block ordering changed"
    assert "CoachMemoryEntry.id" in _COACH_AGENT_SRC, "_memory_block ordering changed"
