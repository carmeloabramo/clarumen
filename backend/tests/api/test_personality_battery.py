"""Guards on the personality battery v2 split (2026-06-06).

Pure-logic + AST checks (no DB fixture in the suite): the compliance
contract is that retired kinds can never be administered again while
stored rows stay readable/deletable. A regression that re-adds schwartz
or wlcs to the POST surface re-opens the licensing exposure that battery
v2 Phase 1 closed (PVQ-21 is CC BY-NC-ND; Spector charges for commercial
use of the WLCS).
"""
from __future__ import annotations

import ast
from pathlib import Path

from app.api.personality import ACTIVE_TESTS, LEGACY_TESTS

_BACKEND = Path(__file__).resolve().parents[2]
_PERSONALITY_API_TREE = ast.parse(
    (_BACKEND / "app" / "api" / "personality.py").read_text(encoding="utf-8")
)
_FRONTEND_TESTS_PAGE = (
    _BACKEND.parent / "frontend" / "src" / "pages" / "PersonalityTests.tsx"
).read_text(encoding="utf-8")


def test_retired_kinds_are_not_active() -> None:
    assert LEGACY_TESTS == {"schwartz", "wlcs"}
    assert not (ACTIVE_TESTS & LEGACY_TESTS), (
        "a retired test kind re-entered ACTIVE_TESTS — POST would "
        "administer a licensed instrument again (battery v2 Phase 1)."
    )


def test_save_result_rejects_legacy_kinds() -> None:
    """save_result must branch on LEGACY_TESTS before the ACTIVE_TESTS
    check — the 410 path is the compliance gate."""
    fn = next(
        node
        for node in ast.walk(_PERSONALITY_API_TREE)
        if isinstance(node, ast.FunctionDef) and node.name == "save_result"
    )
    src = ast.unparse(fn)
    assert "LEGACY_TESTS" in src and "410" in src, (
        "save_result no longer rejects legacy kinds with 410 — retired "
        "licensed instruments would be administrable again."
    )


def test_replacements_are_active() -> None:
    """Battery v2 Phase 2: the replacement kinds must be administrable."""
    assert {"wip", "work_agency"} <= ACTIVE_TESTS


def test_strategy_context_new_kind_wins() -> None:
    """The legacy schwartz/wlcs render branches must be `elif` fallbacks
    behind their replacements (wip / work_agency) — rendering both would
    double-count the values/agency signal for migrated accounts."""
    src = (_BACKEND / "app" / "agents" / "__init__.py").read_text(encoding="utf-8")
    for new_kind, legacy_kind in (("wip", "schwartz"), ("work_agency", "wlcs")):
        new_pos = src.find(f'if "{new_kind}" in by_kind')
        legacy_pos = src.find(f'elif "{legacy_kind}" in by_kind')
        assert new_pos != -1, f"_strategy_context lost the {new_kind} render block"
        assert legacy_pos != -1, (
            f"_strategy_context's {legacy_kind} branch is no longer an elif "
            f"fallback behind {new_kind} — new-kind-wins precedence broken."
        )
        assert new_pos < legacy_pos, (
            f"{legacy_kind} renders before {new_kind} — precedence inverted."
        )


def test_licensed_item_banks_left_the_repo() -> None:
    """The compliance fix is the ITEMS leaving the codebase, not just the
    UI hiding them. Sentinel phrases from the removed verbatim banks must
    not reappear in the test page (PVQ-21 portrait / WLCS item)."""
    for sentinel in (
        "It's important to him to be rich",  # PVQ-21 portrait (pow)
        "Getting the job you want is mostly a matter of luck",  # WLCS item
    ):
        assert sentinel not in _FRONTEND_TESTS_PAGE, (
            f"licensed item text re-entered PersonalityTests.tsx: {sentinel!r}"
        )
