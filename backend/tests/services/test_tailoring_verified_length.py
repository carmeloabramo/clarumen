"""Guards on the verified-length tailoring wiring (2026-06-07 ship).

The field failure this pins: a tailored CV rendered 3 pages even after a
condense pass, because nothing ever re-measured condense output. House
AST/structure pattern (see test_assessment_drain.py): pin the wiring whose
absence made the incident possible.
"""
from __future__ import annotations

import ast
from pathlib import Path

from app.agents import tailoring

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
    condense_at = src.index("tailoring.condense_cv")
    # rindex: the endpoint also renders BEFORE the LLM call (fresh measure for
    # the steer) — the verification property is that the LAST render comes
    # after the condense.
    render_at = src.rindex("pdf.render_cv")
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
    """The {steer} placeholder carries the quantified cut instruction (line
    count when fill is measured, pct fallback otherwise); {pages} is the
    factual anchor. Both must survive prompt edits."""
    assert "{steer}" in _TAILORING_SRC and "{pages}" in _TAILORING_SRC
    assert "_overage_steer" in ast.unparse(_fn(_TAILORING_SRC, "condense_cv")), (
        "condense_cv no longer computes the quantified overage steer"
    )


def test_condense_endpoint_measures_fresh_and_early_exits() -> None:
    """Before spending an LLM call, the endpoint re-renders to get a fresh
    page count + last-page fill, and returns without condensing when the
    draft already fits. Losing either re-opens stale-pages condensing or
    downgrades every steer to the pct fallback."""
    src = ast.unparse(_fn(_JOBS_SRC, "condense_tailored_cv"))
    pre_measure_at = src.index("pdf.render_cv")
    llm_at = src.index("condense_cv(")
    assert pre_measure_at < llm_at, (
        "condense endpoint no longer measures before the LLM call"
    )
    assert "pages_now <= 2" in src, "condense lost its already-fits early exit"
    assert "last_page_fill" in src, "condense no longer passes the fill to the steer"
    assert "last_page_text" in src, (
        "condense no longer tells the steer WHERE the overflow sits — the "
        "six 3->3 passes (2026-06-07) come back"
    )
    assert "attempt" in src, "condense lost the retry-escalation attempt"


def test_latest_prompt_body_is_anonymized() -> None:
    """The v9 worked example carried the real user's employment history into
    the platform-wide prompt; v10 anonymized it. This pins that no real
    employer/identity strings re-enter the canonical body — checked against
    the LATEST tailoring migration so the guard follows the prompt forward."""
    latest = sorted((_BACKEND / "alembic" / "versions").glob("0*_tailoring_*.py"))[-1]
    new_content = latest.read_text(encoding="utf-8").split("_NEW_CONTENT = ")[1]
    for leak in ("Ericsson", "AstraZeneca", "Excellerate", "Carmelo", "Abramo"):
        assert leak not in new_content, f"real-history leak in {latest.name}: {leak}"
    assert any(n in new_content for n in ("Northwind", "Vextra", "Apex")), (
        "anonymized worked example missing"
    )
    assert "# Summary descriptor calibration" in new_content, (
        "prompt lost the descriptor calibration section"
    )
    assert "foot of the CV" in new_content, (
        "prompt lost the bottom-placed Skills strip (v13) — the keyword "
        "strip would reclaim the top third's narrative real estate"
    )


def test_role_placements_threaded_and_narrative_tail() -> None:
    """v15: per-role placement overrides flow through both endpoints (and
    persist on the job), and the tail is the Other-experiences narrative
    paragraph — losing either reverts to cutoff-only control or the
    5-6-line clustered bullets."""
    for endpoint in ("tailor", "condense_tailored_cv"):
        src = ast.unparse(_fn(_JOBS_SRC, endpoint))
        assert "role_placements" in src, f"{endpoint} no longer threads placements"
    latest = sorted((_BACKEND / "alembic" / "versions").glob("0*_tailoring_*.py"))[-1]
    body = latest.read_text(encoding="utf-8").split("_NEW_CONTENT = ")[1]
    assert "# Other experiences" in body, "prompt lost the narrative tail"
    assert "ROLE PLACEMENT" in body, "prompt lost placement-directive support"
    assert "Earlier Experience" not in body, "stale clustered-tail reference"


def test_role_cutoff_drop_references_current_section_name() -> None:
    """`_ROLE_CUTOFF_DROP` (the per-call steering string for the DROP
    treatment) predates the v15 rename of the clustered tail to '## Other
    experiences' and still said 'Earlier Experience' — a stale section name
    that no longer exists in the canonical prompt. Unlike
    test_role_placements_threaded_and_narrative_tail above (which checks the
    migration's prompt BODY), this pins the module-level steering constant
    itself."""
    assert "Earlier Experience" not in tailoring._ROLE_CUTOFF_DROP
    assert "Other experiences" in tailoring._ROLE_CUTOFF_DROP


def test_v14_tagline_header_contract() -> None:
    """v14 hand-made header shape: the prompt demands a tagline-first,
    headingless-summary output, and tailoring applies the
    contact-after-summary header mode. Losing either reverts to the
    `## Summary` + contact-under-name shape."""
    latest = sorted((_BACKEND / "alembic" / "versions").glob("0*_tailoring_*.py"))[-1]
    prompt_body = latest.read_text(encoding="utf-8").split("_NEW_CONTENT = ")[1]
    assert "K1 | K2 | K3 | K4" in prompt_body, "prompt lost the tagline contract"
    assert "Start the body at `## Summary`" not in prompt_body, (
        "prompt reverted to the headed-Summary shape"
    )
    assert _TAILORING_SRC.count("contact_after_summary=True") == 2, (
        "tailor_cv/condense_cv no longer apply the v14 header mode"
    )


def test_endpoints_pass_renderer_owned_title() -> None:
    """Since v11 the target job title is a deterministic subtitle from
    Job.title — both endpoints must thread it, and the prompt must tell the
    model not to emit the title itself. Losing either resurrects the
    full-width `##` title heading (user-reported 2026-06-07)."""
    for endpoint in ("tailor", "condense_tailored_cv"):
        src = ast.unparse(_fn(_JOBS_SRC, endpoint))
        assert "target_title" in src, f"{endpoint} no longer passes target_title"
    latest = sorted((_BACKEND / "alembic" / "versions").glob("0*_tailoring_*.py"))[-1]
    body = latest.read_text(encoding="utf-8").split("_NEW_CONTENT = ")[1]
    # Invariant, not wording: the prompt must still forbid model-emitted
    # target titles (the v11 rule, rephrased by v14's header splice).
    assert "do not emit" in body.lower() and "target job title" in body, (
        "prompt no longer forbids model-emitted title headings"
    )


def test_cv_pdf_preview_is_inline() -> None:
    """The iframe preview must get inline disposition by default, with
    `?download=1` opting into attachment. Reverting to attachment-always
    turns every auto-condense preview refresh into an unsolicited browser
    download (3 files per tailor, user-reported 2026-06-07)."""
    src = ast.unparse(_fn(_JOBS_SRC, "serve_cv_pdf"))
    assert "download" in src, "serve_cv_pdf lost its download query param"
    assert "'inline'" in src or '"inline"' in src, (
        "serve_cv_pdf no longer defaults the preview to inline disposition"
    )


def test_frontend_runs_bounded_auto_condense() -> None:
    """The UI loop must exist (auto-condense after an over-budget tailor)
    and must be bounded — an unbounded retry loop burns LLM spend."""
    assert "MAX_AUTO_PASSES" in _VIEW_SRC, "frontend lost the bounded auto-condense loop"
    assert "autoCondense" in _VIEW_SRC
    assert "stillTooLong" in _VIEW_SRC, (
        "frontend no longer surfaces the still-too-long terminal state"
    )
