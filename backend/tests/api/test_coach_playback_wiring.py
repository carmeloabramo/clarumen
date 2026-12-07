"""Static guards on playback-mode wiring in `api/coach.py` and the agent.

House style for `api/coach.py` (see test_coach_distress_ordering.py): the
endpoints stream SSE over Postgres-only models, so the invariants are pinned
structurally. The rules themselves are unit tested in
tests/services/test_coach_playback.py; the hint store and the admin switch
against real Postgres in tests/integration/test_coach_playback_pg.py.
"""
from __future__ import annotations

import ast
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_API = ast.parse((_BACKEND / "app" / "api" / "coach.py").read_text(encoding="utf-8"))
_AGENT = ast.parse((_BACKEND / "app" / "agents" / "coach.py").read_text(encoding="utf-8"))


def _fn(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def test_send_message_threads_extra_blocks_into_the_stream() -> None:
    src = ast.unparse(_fn(_API, "send_message"))
    assert "extra_blocks=extra_blocks or None" in src
    assert "coach_playback.PLAYBACK_PROMPT_KIND" in src


def test_send_message_decides_ready_server_side_and_reports_it() -> None:
    src = ast.unparse(_fn(_API, "send_message"))
    assert "coach_playback.decide_ready(" in src
    # A distress handoff must never trigger a playback.
    assert "None if distressed else coach_playback.decide_ready(" in src
    assert "'ready': bool(ready_source)" in src
    assert "assistant_msg['ready'] = True" in src


def test_send_message_computes_turns_left_from_the_reserved_count() -> None:
    src = ast.unparse(_fn(_API, "send_message"))
    assert "turns_used = reserve_quota(db, aid, 'coach_turns'" in src
    assert "free_limits(db)['coach_turns'] - turns_used" in src


def test_synthesize_accepts_a_trigger_and_keeps_chat_open_on_auto() -> None:
    fn = _fn(_API, "synthesize_session")
    assert "trigger" in {a.arg for a in fn.args.args}
    src = ast.unparse(fn)
    assert "if trigger != 'auto':\n                fresh.phase = 'synthesis'" in src


def test_auto_insufficient_depth_releases_quota_before_storing_hint() -> None:
    """The coach_sessions unit is reserved in the same transaction; committing
    the hint without rolling back first would spend the free allowance on a
    failed playback."""
    src = ast.unparse(_fn(_API, "synthesize_session"))
    rollback = src.index("db.rollback()")
    store = src.index("_store_depth_hint(db")
    assert rollback < store


def test_build_system_places_extra_blocks_before_tone_and_language() -> None:
    src = ast.unparse(_fn(_AGENT, "_build_system"))
    assert src.index("extra_blocks") < src.index("_TONE_DIRECTIVES")
    assert src.index("for extra in extra_blocks") > src.index("addendum_kind")


def test_stream_reports_the_marker_via_meta() -> None:
    src = ast.unparse(_fn(_AGENT, "coach_turn_stream"))
    assert "meta['ready'] = has_ready_marker(accumulated)" in src


def test_client_config_endpoint_exposes_the_switch() -> None:
    fn = _fn(_API, "get_client_config")
    src = ast.unparse(fn)
    assert "get_coach_config(db).auto_synthesis" in src
    assert "current_account_id" in src  # signed-in users only


def test_admin_update_leaves_the_switch_alone_when_omitted() -> None:
    """Older admin clients don't send the field; it must not reset to off."""
    from app.api.admin import PlatformConfigUpdate

    body = PlatformConfigUpdate(
        global_daily_budget_cents=0,
        account_daily_budget_cents=0,
        coach_max_chars_per_message=4000,
        coach_max_turns_per_session=50,
    )
    assert body.coach_auto_synthesis is None
    admin = ast.parse((_BACKEND / "app" / "api" / "admin.py").read_text(encoding="utf-8"))
    src = ast.unparse(_fn(admin, "update_settings"))
    assert "if body.coach_auto_synthesis is not None:" in src


def test_spent_free_synthesis_disables_playback() -> None:
    src = ast.unparse(_fn(_API, "send_message"))
    assert "free_limits(db)['coach_sessions']" in src
    assert "and can_synthesize" in src


def test_budget_refusal_releases_the_reserved_unit_first() -> None:
    """log_refusal commits on the request session; without a rollback first it
    would commit the coach_sessions claim of a synthesis that never ran."""
    src = ast.unparse(_fn(_API, "synthesize_session"))
    i = src.index("log_refusal(db, aid, 'coach', '<synthesize>', 'budget_exceeded')")
    assert src.rfind("db.rollback()", 0, i) > src.rfind("except BudgetExceeded", 0, i)


def test_auto_retry_after_success_returns_existing_directions() -> None:
    src = ast.unparse(_fn(_API, "synthesize_session"))
    guard = src.index("if trigger == 'auto' and session.synthesis is not None:")
    assert guard < src.index("reserve_quota(db, aid, 'coach_sessions'")
