"""Guards on the P1 session-history surface (GET /coach/sessions) and the
`_core` memory exposure.

Two layers, matching the suite's house styles:

1. Import-level model/contract tests — the summary model's field set is
   the load-bearing decision (excluding `messages` and `synthesis` keeps
   the list cheap; CoachSessionOut embeds both), and `_core` must stay
   out of the session-context allowlist.

2. AST wiring tests (shape of ``test_coach_save_to_library.py``) pinning
   the invariants that would regress silently:

   - ``list_sessions`` scopes to ``account_id`` in the WHERE clause (the
     only auth layer on this read).
   - it column-selects rather than loading full ORM rows (full rows drag
     every session's transcript + synthesis JSONB into memory per list
     render).
   - it orders by ``updated_at`` desc (close order — what the history
     panel presents as recency).
   - it validates ``status`` and ``context`` against the module
     allowlists (open string filters were rejected for
     latest-closed-synthesis for the same reason).
   - ``get_coach_memory`` special-cases the ``_CORE_CONTEXT`` sentinel.
"""
from __future__ import annotations

import ast
from pathlib import Path

from app.agents.coach_memory import _CORE_CONTEXT
from app.api.coach import (
    _ALLOWED_CONTEXTS,
    _ALLOWED_LIST_STATUSES,
    CoachSessionOut,
    CoachSessionSummaryOut,
)

_BACKEND = Path(__file__).resolve().parents[2]
_COACH_API_TREE = ast.parse(
    (_BACKEND / "app" / "api" / "coach.py").read_text(encoding="utf-8")
)


# ── model / contract guards ──────────────────────────────────────────────────


def test_summary_model_excludes_heavy_fields() -> None:
    """The whole point of the summary shape: no transcript, no synthesis
    payload. If either sneaks in, the history list ships every session's
    full JSONB on each render."""
    fields = set(CoachSessionSummaryOut.model_fields)
    assert "messages" not in fields
    assert "synthesis" not in fields
    assert fields == {
        "id",
        "title",
        "context",
        "synthesis_kind",
        "has_synthesis",
        "status",
        "created_at",
        "updated_at",
    }


def test_summary_model_is_subset_of_full_session_out_plus_flag() -> None:
    """Every summary field except the derived `has_synthesis` flag must
    exist on CoachSessionOut — the summary is a projection, not a second
    source of truth."""
    full = set(CoachSessionOut.model_fields)
    for f in CoachSessionSummaryOut.model_fields:
        if f == "has_synthesis":
            continue
        assert f in full, f"summary field `{f}` has no CoachSessionOut counterpart"


def test_core_sentinel_stays_out_of_session_contexts() -> None:
    """`_core` is a memory-endpoint-only sentinel. If it ever lands in
    _ALLOWED_CONTEXTS, POST /sessions could create sessions in the
    account-wide memory bucket."""
    assert _CORE_CONTEXT == "_core"
    assert _CORE_CONTEXT not in _ALLOWED_CONTEXTS


def test_list_statuses_are_the_closed_vocabulary() -> None:
    assert _ALLOWED_LIST_STATUSES == {"open", "closed"}


# ── AST wiring guards ────────────────────────────────────────────────────────


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _compares_attribute(fn: ast.AST, obj_name: str, attr: str) -> bool:
    """True when the function contains a comparison whose left side is
    `<obj_name>.<attr>` (e.g. `CoachSession.account_id == aid`)."""
    for node in ast.walk(fn):
        if not isinstance(node, ast.Compare):
            continue
        left = node.left
        if (
            isinstance(left, ast.Attribute)
            and isinstance(left.value, ast.Name)
            and left.value.id == obj_name
            and left.attr == attr
        ):
            return True
    return False


def _select_call(fn: ast.AST) -> ast.Call:
    for node in ast.walk(fn):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "select"
        ):
            return node
    raise AssertionError("no select() call found")


def test_list_sessions_scopes_to_account() -> None:
    fn = _find_function(_COACH_API_TREE, "list_sessions")
    assert _compares_attribute(fn, "CoachSession", "account_id"), (
        "list_sessions no longer filters on CoachSession.account_id — "
        "the WHERE clause is the only ownership gate on this read."
    )


def test_list_sessions_column_selects_not_full_rows() -> None:
    """select(CoachSession) would load every session's messages +
    synthesis JSONB per list render. The select() args must all be
    column attributes (or labeled expressions), never the bare entity."""
    fn = _find_function(_COACH_API_TREE, "list_sessions")
    sel = _select_call(fn)
    for arg in sel.args:
        assert not (isinstance(arg, ast.Name) and arg.id == "CoachSession"), (
            "list_sessions selects the full CoachSession entity — "
            "column-select regressed to full-row loading."
        )


def test_list_sessions_orders_by_updated_at_desc() -> None:
    fn = _find_function(_COACH_API_TREE, "list_sessions")
    for node in ast.walk(fn):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "desc"
            and isinstance(node.func.value, ast.Attribute)
            and node.func.value.attr == "updated_at"
        ):
            return
    raise AssertionError("list_sessions no longer orders by updated_at.desc()")


def test_list_sessions_validates_status_and_context() -> None:
    """Both filters must be allowlist-validated — the same open-string
    rejection latest-closed-synthesis applies to `kind`."""
    fn = _find_function(_COACH_API_TREE, "list_sessions")
    names = {
        node.id
        for node in ast.walk(fn)
        if isinstance(node, ast.Name)
    }
    assert "_ALLOWED_LIST_STATUSES" in names
    assert "_ALLOWED_CONTEXTS" in names


def test_memory_endpoint_special_cases_core_sentinel() -> None:
    fn = _find_function(_COACH_API_TREE, "get_coach_memory")
    names = {
        node.id
        for node in ast.walk(fn)
        if isinstance(node, ast.Name)
    }
    assert "_CORE_CONTEXT" in names, (
        "get_coach_memory no longer references _CORE_CONTEXT — the "
        "cross-context memory card on /coach's ready phase 422s without it."
    )
