"""Guards on commitment capture at session close (C-P1-10, Batch 8).

Two layers, matching the suite's house styles:

1. Pure-logic unit tests for ``_validate_commitment_json`` — the seam
   where untrusted LLM output meets the coach_commitments table. Same
   no-DB approach as ``test_coach_save_to_library.py`` layer 1.

2. AST wiring tests (shape of ``test_coach_tone_wiring.py``) pinning:

   - both close paths (``close_session`` + ``save_session_to_library``)
     call ``capture_commitment`` — without it the commitment silently
     stops being captured on one path and the opening ritual checks on
     stale data;
   - ``capture_commitment`` routes through ``call()`` — pins the
     no-fifth-``call()``-bypass rule (CLAUDE.md: only four documented
     bypasses exist; commitment extraction is NOT one of them).
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

from app.agents.coach_commitment import _MAX_FIELD_CHARS, _validate_commitment_json

_BACKEND = Path(__file__).resolve().parents[2]
_COACH_API_TREE = ast.parse(
    (_BACKEND / "app" / "api" / "coach.py").read_text(encoding="utf-8")
)
_COMMITMENT_AGENT_TREE = ast.parse(
    (_BACKEND / "app" / "agents" / "coach_commitment.py").read_text(encoding="utf-8")
)
_WRAPUP_AGENT_TREE = ast.parse(
    (_BACKEND / "app" / "agents" / "coach_wrapup.py").read_text(encoding="utf-8")
)
_COACH_AGENT_TREE = ast.parse(
    (_BACKEND / "app" / "agents" / "coach.py").read_text(encoding="utf-8")
)


# ── _validate_commitment_json ────────────────────────────────────────────────


def test_valid_full_commitment_passes() -> None:
    raw = json.dumps(
        {
            "commitment": {
                "next_step": "Email my manager about the secondment",
                "due": "by Friday",
                "obstacle": "quarterly review might eat the week",
                "accountability": "I'll tell my partner tonight",
            }
        }
    )
    cleaned = _validate_commitment_json(raw)
    assert cleaned == {
        "next_step": "Email my manager about the secondment",
        "due": "by Friday",
        "obstacle": "quarterly review might eat the week",
        "accountability": "I'll tell my partner tonight",
    }


def test_optional_fields_null_or_missing_normalise_to_none() -> None:
    cleaned = _validate_commitment_json(
        {"commitment": {"next_step": "Update my CV", "due": None}}
    )
    assert cleaned == {
        "next_step": "Update my CV",
        "due": None,
        "obstacle": None,
        "accountability": None,
    }


def test_null_commitment_is_contractual_no_op() -> None:
    assert _validate_commitment_json('{"commitment": null}') is None


def test_missing_or_blank_next_step_rejected() -> None:
    assert _validate_commitment_json({"commitment": {"due": "Friday"}}) is None
    assert _validate_commitment_json({"commitment": {"next_step": "   "}}) is None
    assert _validate_commitment_json({"commitment": {"next_step": 42}}) is None


def test_fields_truncated_to_cap() -> None:
    long = "x" * (_MAX_FIELD_CHARS + 100)
    cleaned = _validate_commitment_json(
        {"commitment": {"next_step": long, "obstacle": long}}
    )
    assert cleaned is not None
    assert len(cleaned["next_step"]) == _MAX_FIELD_CHARS
    assert len(cleaned["obstacle"]) == _MAX_FIELD_CHARS


def test_markdown_fenced_output_parses() -> None:
    raw = '```json\n{"commitment": {"next_step": "Book the course"}}\n```'
    cleaned = _validate_commitment_json(raw)
    assert cleaned is not None and cleaned["next_step"] == "Book the course"


def test_garbage_returns_none_never_raises() -> None:
    for garbage in ("not json", "", None, 42, [], {"commitment": "a string"}):
        assert _validate_commitment_json(garbage) is None


def test_non_string_optional_fields_normalise_to_none() -> None:
    cleaned = _validate_commitment_json(
        {"commitment": {"next_step": "Ship it", "due": 5, "obstacle": ["x"]}}
    )
    assert cleaned == {
        "next_step": "Ship it",
        "due": None,
        "obstacle": None,
        "accountability": None,
    }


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


def test_close_session_captures_commitment() -> None:
    fn = _find_function(_COACH_API_TREE, "close_session")
    assert _calls_function(fn, "wrap_up_session"), (
        "close_session no longer captures the closing commitment — the "
        "next session's opening ritual would check on a stale (or absent) "
        "commitment for sessions closed without saving (C-P1-10)."
    )


def test_save_to_library_captures_commitment() -> None:
    fn = _find_function(_COACH_API_TREE, "save_session_to_library")
    assert _calls_function(fn, "wrap_up_session"), (
        "save_session_to_library no longer captures the closing commitment "
        "— sessions closed via the library path would silently skip the "
        "capture that close_session performs (C-P1-10)."
    )


def test_wrap_up_folds_memory_and_keeps_both_commitment_paths() -> None:
    """The wrap-up (0229) must fold memory, persist the combined call's
    commitment, AND keep the separate capture as its fallback, or a session
    the idle sweep already folded would lose its commitment."""
    fn = _find_function(_WRAPUP_AGENT_TREE, "wrap_up_session")
    for callee in ("compact_coach_memory", "persist_commitment", "capture_commitment"):
        assert _calls_function(fn, callee), f"wrap_up_session no longer calls {callee}"


def test_build_system_injects_commitment_block() -> None:
    fn = _find_function(_COACH_AGENT_TREE, "_build_system")
    assert _calls_function(fn, "_commitment_block"), (
        "_build_system no longer injects the open-commitment block — "
        "commitments would be captured at close but never surfaced, so "
        "the opening ritual's check-in directive (coach_system v8) would "
        "reference a block that never exists (C-P1-10)."
    )


def test_capture_commitment_routes_through_call() -> None:
    fn = _find_function(_COMMITMENT_AGENT_TREE, "capture_commitment")
    assert _calls_function(fn, "call"), (
        "capture_commitment no longer routes through agents.call() — "
        "commitment extraction would bypass budget accounting + usage "
        "logging. Only four documented call() bypasses exist (CLAUDE.md); "
        "this is not one of them."
    )


# ── Commitment review (migration 0201, plan Step 1) ──────────────────────────


def _assigned_attrs(fn: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute):
                    names.add(target.attr)
    return names


def test_commitments_are_listable() -> None:
    fn = _find_function(_COACH_API_TREE, "list_commitments")
    src = ast.unparse(fn)
    assert "CoachCommitment.account_id == aid" in src, (
        "the list must be scoped to the caller's account"
    )


def test_review_writes_status_and_resolved_at_together() -> None:
    fn = _find_function(_COACH_API_TREE, "review_commitment")
    assigned = _assigned_attrs(fn)
    for attr in ("status", "resolved_at", "review_kind", "review_note"):
        assert attr in assigned, f"review must write {attr}"
    src = ast.unparse(fn)
    assert "'reviewed'" in src


def test_review_checks_ownership_with_the_404_idiom() -> None:
    fn = _find_function(_COACH_API_TREE, "review_commitment")
    src = ast.unparse(fn)
    assert "account_id != aid" in src, (
        "ownership check must use the `!= aid → 404` idiom (accept_proposal)"
    )
    assert "status_code=404" in src


def test_review_is_consent_gated_and_filters_the_note() -> None:
    fn = _find_function(_COACH_API_TREE, "review_commitment")
    assert _calls_function(fn, "_require_coach_consent"), (
        "the review writes text that feeds a coach context block — Art. 9 gate"
    )
    assert _calls_function(fn, "scan"), "the note must pass injection_filter.scan"
