"""Guards on the coach save-to-library flow (2026-06-05 bugfix).

Two layers, matching the suite's house styles:

1. Pure-logic unit tests for ``_resolve_direction_role_ids`` — the seam
   where untrusted LLM-echoed role ids meet the account's real
   career_roles. Same no-DB approach as ``test_master_cv_staleness.py``.

2. AST wiring tests (shape of ``test_coach_tone_wiring.py``) pinning the
   invariants that made the original bug possible when absent. Since the
   P1-15 extraction (Batch 5) the mutation lives in
   ``services/coach_library.py::save_synthesis_to_library``; the route
   keeps transport concerns. The guards are split accordingly:

   - ``save_synthesis_to_library`` (service) writes ``composed_at`` —
     without it the same save bumps the positioning/achievements
     timestamps and the slot is instantly stale against an old (or NULL)
     composed_at.
   - it closes the session (``session.status`` assignment) — without it
     the coach page re-renders the synthesis review view forever.
   - ``save_session_to_library`` (route) delegates to the service and
     folds the session into coach memory (``compact_coach_memory``).
   - both synthesize agent paths route the trigger message through
     ``_synthesis_trigger_message``, which references
     ``_role_manifest_block`` — otherwise the v4 prompt's `role_ids`
     contract has no manifest to resolve against and every save silently
     degrades to the all-roles fallback.
"""
from __future__ import annotations

import ast
from pathlib import Path
from uuid import uuid4

from app.services.coach_library import _resolve_direction_role_ids

_BACKEND = Path(__file__).resolve().parents[2]
_COACH_API_TREE = ast.parse(
    (_BACKEND / "app" / "api" / "coach.py").read_text(encoding="utf-8")
)
_COACH_SERVICE_TREE = ast.parse(
    (_BACKEND / "app" / "services" / "coach_library.py").read_text(encoding="utf-8")
)
_COACH_AGENT_TREE = ast.parse(
    (_BACKEND / "app" / "agents" / "coach.py").read_text(encoding="utf-8")
)
_STRATEGY_API_TREE = ast.parse(
    (_BACKEND / "app" / "api" / "strategy.py").read_text(encoding="utf-8")
)


# ── _resolve_direction_role_ids ──────────────────────────────────────────────

OWNED = [uuid4(), uuid4(), uuid4()]
OWNED_SET = set(OWNED)


def test_valid_emitted_ids_resolve_in_order() -> None:
    direction = {"role_ids": [str(OWNED[1]), str(OWNED[0])]}
    resolved, dropped, used_fallback = _resolve_direction_role_ids(direction, OWNED_SET, OWNED)
    assert resolved == [OWNED[1], OWNED[0]]
    assert dropped == 0
    assert used_fallback is False


def test_foreign_ids_dropped_partial_survives() -> None:
    foreign = uuid4()
    direction = {"role_ids": [str(OWNED[2]), str(foreign)]}
    resolved, dropped, used_fallback = _resolve_direction_role_ids(direction, OWNED_SET, OWNED)
    assert resolved == [OWNED[2]]
    assert dropped == 1
    assert used_fallback is False


def test_garbled_ids_dropped_partial_survives() -> None:
    direction = {"role_ids": ["not-a-uuid", str(OWNED[0]), 42]}
    resolved, dropped, used_fallback = _resolve_direction_role_ids(direction, OWNED_SET, OWNED)
    assert resolved == [OWNED[0]]
    assert dropped == 2
    assert used_fallback is False


def test_duplicates_deduplicated_not_counted_as_dropped() -> None:
    direction = {"role_ids": [str(OWNED[0]), str(OWNED[0])]}
    resolved, dropped, used_fallback = _resolve_direction_role_ids(direction, OWNED_SET, OWNED)
    assert resolved == [OWNED[0]]
    assert dropped == 0
    assert used_fallback is False


def test_missing_key_falls_back_to_all_roles() -> None:
    """Pre-v4 synthesis (no role_ids key) must yield the all-roles config
    so the slot is never Recompose-unsafe under a coach-written CV."""
    resolved, dropped, used_fallback = _resolve_direction_role_ids({}, OWNED_SET, OWNED)
    assert resolved == OWNED
    assert dropped == 0
    assert used_fallback is True


def test_all_unresolvable_falls_back_to_all_roles() -> None:
    direction = {"role_ids": [str(uuid4()), "garbage"]}
    resolved, dropped, used_fallback = _resolve_direction_role_ids(direction, OWNED_SET, OWNED)
    assert resolved == OWNED
    assert dropped == 2
    assert used_fallback is True


def test_non_list_role_ids_falls_back_to_all_roles() -> None:
    direction = {"role_ids": "slot_1"}  # LLM shape error
    resolved, dropped, used_fallback = _resolve_direction_role_ids(direction, OWNED_SET, OWNED)
    assert resolved == OWNED
    assert dropped == 0
    assert used_fallback is True


def test_fallback_returns_copy_not_alias() -> None:
    """The fallback list must not alias the caller's all_role_ids — the
    endpoint assigns it onto an ORM ARRAY column per slot."""
    resolved, _, _ = _resolve_direction_role_ids({}, OWNED_SET, OWNED)
    assert resolved == OWNED and resolved is not OWNED


# ── AST wiring guards ────────────────────────────────────────────────────────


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


def test_save_to_library_sets_composed_at() -> None:
    fn = _find_function(_COACH_SERVICE_TREE, "save_synthesis_to_library")
    assert _assigns_attribute(fn, "row", "composed_at"), (
        "save_synthesis_to_library no longer writes row.composed_at — the "
        "save bumps the positioning/achievements timestamps that "
        "_master_cv_is_stale compares against, so every coach-saved slot "
        "would show the stale banner immediately (2026-06-05 bug)."
    )


def test_save_to_library_closes_session() -> None:
    fn = _find_function(_COACH_SERVICE_TREE, "save_synthesis_to_library")
    assert _assigns_attribute(fn, "session", "status"), (
        "save_synthesis_to_library no longer closes the session — the "
        "coach page re-renders the synthesis review view on every revisit "
        "(2026-06-05 bug)."
    )


def test_save_to_library_route_delegates_to_service() -> None:
    fn = _find_function(_COACH_API_TREE, "save_session_to_library")
    assert _calls_function(fn, "save_synthesis_to_library"), (
        "save_session_to_library no longer delegates to "
        "services/coach_library.py::save_synthesis_to_library — the "
        "service-tree guards in this file pin a function the route does "
        "not run (P1-15 extraction)."
    )


def test_save_to_library_compacts_memory() -> None:
    fn = _find_function(_COACH_API_TREE, "save_session_to_library")
    # Since 0229 the fold runs inside wrap_up_session (agents/coach_wrapup.py,
    # whose own guard is in test_coach_commitments.py).
    assert _calls_function(fn, "wrap_up_session"), (
        "save_session_to_library no longer folds the closed session into "
        "coach memory — sessions saved via the library path would silently "
        "skip the per-context digest that close_session maintains."
    )


def test_save_to_library_writes_role_ids() -> None:
    fn = _find_function(_COACH_SERVICE_TREE, "save_synthesis_to_library")
    assert _assigns_attribute(fn, "row", "role_ids"), (
        "save_synthesis_to_library no longer writes row.role_ids — slots "
        "show 'no roles selected yet' under a coach-written CV and a "
        "Recompose would run from an empty config (2026-06-05 bug)."
    )


def test_save_to_library_writes_config_source() -> None:
    fn = _find_function(_COACH_SERVICE_TREE, "save_synthesis_to_library")
    assert _assigns_attribute(fn, "row", "config_source"), (
        "save_synthesis_to_library no longer writes row.config_source — "
        "the Strategy Library loses the coach-built banner and the "
        "all-roles-fallback badge (migration 0138 UX follow-up)."
    )


def test_manual_config_put_clears_config_source() -> None:
    """PUT /strategy/master-cvs/{slot} must reset config_source when the
    user submits role_ids / achievement_ids_by_role — otherwise the
    coach-built banner survives a manual reconfiguration and lies."""
    fn = _find_function(_STRATEGY_API_TREE, "update_master_cv")
    assert _assigns_attribute(fn, "row", "config_source"), (
        "update_master_cv no longer clears row.config_source on manual "
        "role/achievement config — the coach-built banner would persist "
        "after the user takes ownership of the selection."
    )


def test_put_config_source_clear_is_conditional_on_role_config() -> None:
    """0138 review S2: the PUT clear must be GUARDED on the body carrying
    role_ids / achievement_ids_by_role. A title-only or content-only PUT
    (e.g. the hand-tune editor's saveContent) must NOT strip coach
    provenance — only taking ownership of the selection does."""
    fn = _find_function(_STRATEGY_API_TREE, "update_master_cv")
    for node in ast.walk(fn):
        if not isinstance(node, ast.If):
            continue
        if not _assigns_attribute(node, "row", "config_source"):
            continue
        test_src = ast.dump(node.test)
        assert "role_ids" in test_src and "achievement_ids_by_role" in test_src, (
            "update_master_cv clears row.config_source under a condition "
            "that no longer references role_ids/achievement_ids_by_role — "
            "a title-only PUT would strip coach provenance."
        )
        return
    raise AssertionError(
        "update_master_cv's row.config_source clear is no longer inside an "
        "If — an unconditional clear strips coach provenance on every PUT, "
        "including the hand-tune editor's content-only saves."
    )


def test_manual_recompose_clears_config_source() -> None:
    """0138 review blocker: POST /strategy/master-cvs/{slot}/compose
    overwrites the coach-written content with a user-initiated
    composition. It must clear config_source or the 'built by your coach
    on <date>' banner survives the Recompose and shows the wrong date."""
    fn = _find_function(_STRATEGY_API_TREE, "compose_master_cv")
    assert _assigns_attribute(fn, "row", "config_source"), (
        "compose_master_cv no longer clears row.config_source — the "
        "coach-built banner outlives a user-initiated Recompose."
    )


def test_both_synthesize_paths_use_trigger_message_helper() -> None:
    """Sync and streaming synthesis must build their trigger message via
    `_synthesis_trigger_message` so the role manifest reaches the v4
    prompt on both paths (and the paths stay byte-identical)."""
    for fn_name in ("coach_synthesize", "coach_synthesize_stream"):
        fn = _find_function(_COACH_AGENT_TREE, fn_name)
        assert _calls_function(fn, "_synthesis_trigger_message"), (
            f"agents/coach.py::{fn_name} no longer routes through "
            "_synthesis_trigger_message — the role manifest will not reach "
            "the synthesis prompt and every save-to-library degrades to "
            "the all-roles fallback."
        )


def test_trigger_message_references_role_manifest() -> None:
    fn = _find_function(_COACH_AGENT_TREE, "_synthesis_trigger_message")
    assert _calls_function(fn, "_role_manifest_block"), (
        "_synthesis_trigger_message no longer references "
        "_role_manifest_block — the v4 prompt's role_ids contract has no "
        "manifest to resolve against."
    )


def test_coach_write_endpoints_require_open_session() -> None:
    """Postmortem 2026-06-22 (a4d003c follow-up): `_get_session_owned_by`
    is status-agnostic so the read endpoint (GET /sessions/{id}) and the
    idempotent /close can both resolve a closed session. The write paths
    must therefore assert openness explicitly via `_require_open`, or a
    closed session could accept a new message / synthesis / library save.
    /close is intentionally NOT in this list — it must stay idempotent
    (double-close is relied on by commitment-capture dedup)."""
    for fn_name in ("send_message", "synthesize_session", "save_session_to_library"):
        fn = _find_function(_COACH_API_TREE, fn_name)
        assert _calls_function(fn, "_require_open"), (
            f"api/coach.py::{fn_name} no longer calls _require_open — a "
            "closed coach session could accept a write because "
            "_get_session_owned_by does not filter on status."
        )
