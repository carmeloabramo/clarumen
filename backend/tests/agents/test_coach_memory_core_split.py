"""Guards on the cross-context core memory split (C-P1-9, Batch 8).

Two layers, matching the suite's house styles:

1. Pure-logic unit tests for ``_split_core_context`` — the seam where
   the compactor's v2 two-part output (migration 0162) meets the two
   coach_memory rows. Graceful degradation matters most: garbled
   sentinels must fall back to v1 behaviour (whole output becomes the
   per-context digest; the '_core' row stays untouched).

2. AST wiring tests pinning:

   - ``compact_coach_memory`` parses through ``_split_core_context`` —
     without it the raw two-part output (sentinels included) lands in
     the per-context digest and the core row never updates;
   - ``_memory_block`` reads the ``'_core'`` sentinel row — without it
     core facts are written at close but never injected, so the
     coach_system v8 core-facts directive references a subsection that
     never renders.
"""
from __future__ import annotations

import ast
from pathlib import Path

from app.agents.coach_memory import (
    _CONTEXT_SENTINEL,
    _CORE_SENTINEL,
    _split_core_context,
)

_BACKEND = Path(__file__).resolve().parents[2]
_MEMORY_AGENT_TREE = ast.parse(
    (_BACKEND / "app" / "agents" / "coach_memory.py").read_text(encoding="utf-8")
)
_COACH_AGENT_SOURCE = (
    (_BACKEND / "app" / "agents" / "coach.py").read_text(encoding="utf-8")
)

_CORE_BODY = "- Cannot relocate (kids in school)\n- Values autonomy over title"
_CONTEXT_BODY = "### Stable themes\n- Drained by context-switching"


# ── _split_core_context ──────────────────────────────────────────────────────


def test_both_sections_present_split_cleanly() -> None:
    text = f"{_CORE_SENTINEL}\n{_CORE_BODY}\n{_CONTEXT_SENTINEL}\n{_CONTEXT_BODY}"
    core, context = _split_core_context(text)
    assert core == _CORE_BODY
    assert context == _CONTEXT_BODY


def test_missing_sentinels_degrade_to_v1_behaviour() -> None:
    """A v1-style response (no sentinels) must land entirely in the
    per-context digest with the core left untouched."""
    core, context = _split_core_context(_CONTEXT_BODY)
    assert core is None
    assert context == _CONTEXT_BODY


def test_garbled_sentinel_order_degrades_without_sentinel_pollution() -> None:
    text = f"{_CONTEXT_SENTINEL}\n{_CONTEXT_BODY}\n{_CORE_SENTINEL}\n{_CORE_BODY}"
    core, context = _split_core_context(text)
    assert core is None
    assert _CORE_SENTINEL not in context and _CONTEXT_SENTINEL not in context
    assert _CONTEXT_BODY in context


def test_one_sentinel_missing_degrades_without_sentinel_pollution() -> None:
    text = f"{_CORE_SENTINEL}\n{_CORE_BODY}\n{_CONTEXT_BODY}"
    core, context = _split_core_context(text)
    assert core is None
    assert _CORE_SENTINEL not in context


def test_empty_core_section_normalises_to_none() -> None:
    text = f"{_CORE_SENTINEL}\n   \n{_CONTEXT_SENTINEL}\n{_CONTEXT_BODY}"
    core, context = _split_core_context(text)
    assert core is None
    assert context == _CONTEXT_BODY


def test_surrounding_whitespace_stripped() -> None:
    text = (
        f"\n\n  {_CORE_SENTINEL}\n\n{_CORE_BODY}\n\n"
        f"{_CONTEXT_SENTINEL}\n\n{_CONTEXT_BODY}\n\n"
    )
    core, context = _split_core_context(text)
    assert core == _CORE_BODY
    assert context == _CONTEXT_BODY


def test_empty_context_section_returns_empty_string() -> None:
    """An empty per-context part must come back falsy so the caller
    skips the write (never overwrite a digest with empty content)."""
    text = f"{_CORE_SENTINEL}\n{_CORE_BODY}\n{_CONTEXT_SENTINEL}\n   "
    core, context = _split_core_context(text)
    assert core == _CORE_BODY
    assert context == ""


# ── AST wiring guards ────────────────────────────────────────────────────────


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _calls_function(fn: ast.AST, callee: str) -> bool:
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else (
            func.attr if isinstance(func, ast.Attribute) else None
        )
        if name == callee:
            return True
    return False


def test_compactor_parses_through_split() -> None:
    fn = _find_function(_MEMORY_AGENT_TREE, "compact_coach_memory")
    assert _calls_function(fn, "_split_core_context"), (
        "compact_coach_memory no longer parses through _split_core_context "
        "— the raw two-part v2 output (sentinel lines included) would land "
        "in the per-context digest and the '_core' row would never update "
        "(C-P1-9)."
    )


def test_memory_block_reads_core_row() -> None:
    tree = ast.parse(_COACH_AGENT_SOURCE)
    fn = _find_function(tree, "_memory_block")
    has_core_constant = any(
        isinstance(node, ast.Constant) and node.value == "_core"
        for node in ast.walk(fn)
    )
    assert has_core_constant, (
        "_memory_block no longer reads the '_core' sentinel row — core "
        "facts would be written at close but never injected, so the "
        "coach_system v8 core-facts directive would reference a subsection "
        "that never renders (C-P1-9)."
    )
