"""Guards on the verified-length tailoring wiring (2026-06-07 ship).

The field failure this pins: a tailored CV rendered 3 pages even after a
condense pass, because nothing ever re-measured condense output. House
AST/structure pattern (see test_assessment_drain.py): pin the wiring whose
absence made the incident possible.
"""
from __future__ import annotations

import ast
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_JOBS_SRC = (_BACKEND / "app" / "api" / "jobs.py").read_text(encoding="utf-8")
_TAILORING_SRC = (_BACKEND / "app" / "agents" / "tailoring.py").read_text(encoding="utf-8")
_VIEW_SRC = (
    _BACKEND.parent / "frontend" / "src" / "components" / "TailoringView.tsx"
).read_text(encoding="utf-8")


def _fn(src: str, name: str) -> ast.FunctionDef:
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"function `{name}` not found")


def test_condense_endpoint_verifies_its_own_output() -> None:
    """The condense endpoint must render + measure what the LLM produced,
    AFTER the condense call. An unmeasured condense pass is the 2026-06-07
    failure: 'condensed' to 3 pages and nobody noticed."""
    src = ast.unparse(_fn(_JOBS_SRC, "condense_tailored_cv"))
    condense_at = src.index("condense_cv")
    render_at = src.index("pdf.render_cv")
    assert render_at > condense_at, (
        "condense endpoint no longer renders its own output after the LLM "
        "call — the unverified-condense hole is back."
    )
    assert "to_pages" in src, "condense JobEvent lost the measured to_pages"


def test_tailor_endpoint_measures_pages() -> None:
    """Tailor must auto-render so the response carries a measured page count
    (frontend orchestration keys off it)."""
    src = ast.unparse(_fn(_JOBS_SRC, "tailor"))
    assert "pdf.render_cv" in src, "tailor lost its post-tailor measurement render"
    assert "assessment_json" in src, (
        "tailor no longer feeds the stored assessment to the agent "
        "(keyword anchoring regression)"
    )


def test_instructions_pass_the_injection_filter() -> None:
    """Free-text instructions are API writes that reach an LLM prompt —
    they must go through the flag-don't-block injection filter in BOTH
    endpoints."""
    for endpoint in ("tailor", "condense_tailored_cv"):
        src = ast.unparse(_fn(_JOBS_SRC, endpoint))
        assert "injection_filter.scan" in src, (
            f"{endpoint} no longer scans user instructions"
        )


def test_condense_directive_keeps_numeric_steer() -> None:
    """The {pct} placeholder is the fix for soft 'make it shorter' language;
    {pages} is the factual anchor. Both must survive prompt edits."""
    assert "{pct}" in _TAILORING_SRC and "{pages}" in _TAILORING_SRC
    assert "_overage_pct" in ast.unparse(_fn(_TAILORING_SRC, "condense_cv")), (
        "condense_cv no longer computes the numeric overage steer"
    )


def test_frontend_runs_bounded_auto_condense() -> None:
    """The UI loop must exist (auto-condense after an over-budget tailor)
    and must be bounded — an unbounded retry loop burns LLM spend."""
    assert "MAX_AUTO_PASSES" in _VIEW_SRC, "frontend lost the bounded auto-condense loop"
    assert "autoCondense" in _VIEW_SRC
    assert "stillTooLong" in _VIEW_SRC, (
        "frontend no longer surfaces the still-too-long terminal state"
    )
