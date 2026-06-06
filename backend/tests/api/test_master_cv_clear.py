"""Wiring guards on POST /strategy/master-cvs/{slot}/clear (2026-06-06).

AST-shape tests in the house style of ``test_coach_save_to_library.py``:
the clear endpoint's contract is "reset the row to its seeded-at-signup
state", which is only enforceable as the full list of field assignments —
a partially-clearing endpoint silently leaves config behind (the exact
failure mode of the pre-feature Edit-advanced workaround this replaces).
"""
from __future__ import annotations

import ast
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_STRATEGY_API_TREE = ast.parse(
    (_BACKEND / "app" / "api" / "strategy.py").read_text(encoding="utf-8")
)


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _assigns_attribute(fn: ast.AST, obj_name: str, attr: str) -> bool:
    for node in ast.walk(fn):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == obj_name
                and target.attr == attr
            ):
                return True
    return False


# Every field the reset contract covers, with the regression each guard
# names. is_linkedin_primary gets its own test below for the sharper
# failure message.
_RESET_FIELDS = (
    "title",
    "content_md",
    "role_ids",
    "achievement_ids_by_role",
    "target_audience",
    "positioning_override",
    "composed_at",
    "config_source",
)


def test_clear_resets_every_contract_field() -> None:
    fn = _find_function(_STRATEGY_API_TREE, "clear_master_cv")
    missing = [f for f in _RESET_FIELDS if not _assigns_attribute(fn, "row", f)]
    assert not missing, (
        f"clear_master_cv no longer resets {missing} — a partial clear "
        "leaves stale config behind on a slot the user believes is wiped "
        "(the failure mode of the old Edit-advanced workaround)."
    )


def test_clear_demotes_linkedin_primary() -> None:
    fn = _find_function(_STRATEGY_API_TREE, "clear_master_cv")
    assert _assigns_attribute(fn, "row", "is_linkedin_primary"), (
        "clear_master_cv stops demoting the LinkedIn primary flag — an "
        "empty slot left as primary keeps steering the LinkedIn generator "
        "with a misleading 'Generated from <slot>' framing."
    )
