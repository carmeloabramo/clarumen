"""Guards on the P4 surface-view telemetry + measurement-integrity fixes.

Three layers, matching the suite's house styles:

1. Import-level contract tests — the Surface Literal and SURFACE_TABS
   allowlist must stay in lockstep (a surface in one but not the other
   either 500s on lookup or silently accepts unvalidated tabs), the tab
   vocabularies must mirror the frontend's unions, and the retention
   constant must exist.

2. AST wiring tests (shape of ``test_funnel_wiring.py``): the
   surface-view handler keeps its rate-limit + track wiring; the
   assessment runner emits ``job_assessed`` (the P4 dead-metric fix —
   ``services/funnel.py::weekly_cohorts`` counts an event nothing
   emitted, so the admin Assessment column read 0 forever); the
   retention sweep anonymises the ``events`` table.

3. Response-contract test — AnalyticsResponse carries ``surface_usage``.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import get_args

from app.api.admin import AnalyticsResponse, SurfaceView
from app.api.funnel import SURFACE_TABS, Surface
from app.services.retention import EVENTS_RETENTION_DAYS

_BACKEND = Path(__file__).resolve().parents[2]
_FUNNEL_API_TREE = ast.parse(
    (_BACKEND / "app" / "api" / "funnel.py").read_text(encoding="utf-8")
)
_RUNNER_TREE = ast.parse(
    (_BACKEND / "app" / "services" / "assessment_runner.py").read_text(encoding="utf-8")
)
_RETENTION_TREE = ast.parse(
    (_BACKEND / "app" / "services" / "retention.py").read_text(encoding="utf-8")
)
_FUNNEL_SERVICE_SRC = (
    _BACKEND / "app" / "services" / "funnel.py"
).read_text(encoding="utf-8")


# ── contract guards ──────────────────────────────────────────────────────────


def test_surface_literal_matches_tab_allowlist_keys() -> None:
    assert set(get_args(Surface)) == set(SURFACE_TABS), (
        "Surface Literal and SURFACE_TABS drifted apart — a surface missing "
        "from the dict KeyErrors in the handler; one missing from the "
        "Literal is unreachable."
    )


def test_tab_vocabularies_mirror_frontend_unions() -> None:
    """Pin the two tabbed surfaces to the frontend's own tab unions
    (StrategyLibrary VALID_TABS, JobDetail TAB_KEYS). If a tab is added
    or renamed on either side, this fails and the other side gets
    updated in the same change — otherwise the frontend's POST 422s
    silently (fire-and-forget) and the tab vanishes from the data."""
    assert SURFACE_TABS["strategy"] == frozenset(
        {"cvs", "achievements", "positioning", "linkedin", "brief"}
    )
    assert SURFACE_TABS["job_detail"] == frozenset(
        {"overview", "assessment", "tailor", "cover", "prep", "mock", "structured", "raw"}
    )


def test_untabbed_surfaces_have_no_allowlist() -> None:
    for surface, tabs in SURFACE_TABS.items():
        if surface not in ("strategy", "job_detail"):
            assert tabs is None, f"surface {surface} unexpectedly grew a tab allowlist"


def test_events_retention_days_matches_auth_policy() -> None:
    assert EVENTS_RETENTION_DAYS == 90


def test_analytics_response_carries_surface_usage() -> None:
    assert "surface_usage" in AnalyticsResponse.model_fields
    assert set(SurfaceView.model_fields) == {"surface", "tab", "views", "accounts"}


# ── AST wiring guards ────────────────────────────────────────────────────────


def _find_function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def _has_track_call(fn: ast.AST, event_name: str) -> bool:
    """Same shape as test_funnel_wiring.py — matches ``track("<name>", …)``
    as bare Name or Attribute call."""
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_track = (
            (isinstance(func, ast.Name) and func.id == "track")
            or (isinstance(func, ast.Attribute) and func.attr == "track")
        )
        if not is_track or not node.args:
            continue
        first = node.args[0]
        if isinstance(first, ast.Constant) and first.value == event_name:
            return True
    return False


def _calls_named(fn: ast.AST, attr_or_name: str) -> bool:
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = (
            func.id
            if isinstance(func, ast.Name)
            else func.attr if isinstance(func, ast.Attribute) else None
        )
        if name == attr_or_name:
            return True
    return False


def test_surface_view_handler_wiring() -> None:
    fn = _find_function(_FUNNEL_API_TREE, "surface_view")
    assert _has_track_call(fn, "surface_viewed"), (
        "surface_view handler dropped track('surface_viewed', ...)"
    )
    assert _calls_named(fn, "check_keyed"), (
        "surface_view handler dropped its rate limit — a stuck effect loop "
        "could flood the events table"
    )


def test_job_assessed_emitted_at_the_completion_choke_point() -> None:
    """The P4 dead-metric fix. run_to_terminal is the single completion
    path for BOTH auto-queued and manually re-queued assessments (the
    manual handler only enqueues), so one emit here backs the
    weekly_cohorts 'job_assessed' column completely."""
    fn = _find_function(_RUNNER_TREE, "run_to_terminal")
    assert _has_track_call(fn, "job_assessed"), (
        "assessment runner no longer emits job_assessed — the Assessment "
        "column in /admin/analytics goes back to reading 0 forever"
    )
    # And the SQL that motivated the fix still references the event.
    assert "job_assessed" in _FUNNEL_SERVICE_SRC


def test_retention_sweep_anonymises_events_table() -> None:
    fn = _find_function(_RETENTION_TREE, "sweep")
    for node in ast.walk(fn):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "update"
            and node.args
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "Event"
        ):
            return
    raise AssertionError(
        "retention.sweep no longer updates the Event table — analytics rows "
        "would keep their account link forever, contradicting the stated "
        "90-day anonymisation position"
    )
