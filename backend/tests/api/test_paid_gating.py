"""The paid-tier gates wired 2026-08-22, pinned against silent removal.

`docs/14-pricing.md:242-251` has listed eight features as "Paywalled entirely
(no free access)" since May 2026. None of them were gated: `require_plan` had
zero call sites, and free accounts had unlimited access to all eight. The
documented intent and the code disagreed for three months without anyone
noticing, because nothing tested the claim.

That is the failure these tests exist to prevent recurring. They assert the
gates are PRESENT, not that they return a particular status — a wiring guard,
matching the AST/source-inspection convention used in tests/api/test_cors_config.py
and TestWorkerWiring, which exists precisely so a guard cannot be removed by
someone who never reads the doc it enforces.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_API = Path(__file__).resolve().parents[2] / "app" / "api"


def _function(path: Path, name: str) -> ast.FunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{path.name}: no function named {name!r}")


def _dependency_names(fn: ast.FunctionDef) -> set[str]:
    """Every `Depends(x)` / `Depends(x())` name in the signature's defaults."""
    names: set[str] = set()
    for default in fn.args.defaults + [d for d in fn.args.kw_defaults if d]:
        if not (isinstance(default, ast.Call) and getattr(default.func, "id", "") == "Depends"):
            continue
        inner = default.args[0] if default.args else None
        if isinstance(inner, ast.Name):
            names.add(inner.id)
        elif isinstance(inner, ast.Call) and isinstance(inner.func, ast.Name):
            names.add(inner.func.id)
    return names


# (file, endpoint function, why the doc says it is paid)
PAID_ENDPOINTS = [
    ("jobs.py", "gen_interview_prep", "Interview prep generation"),
    ("jobs.py", "serve_cv_docx", "DOCX export"),
    ("jobs.py", "serve_cover_letter_docx", "DOCX export"),
    ("strategy.py", "generate_linkedin_profile", "LinkedIn variant generation"),
    ("strategy.py", "compose_career_brief", "Career Brief PDF"),
    ("career_base.py", "regenerate_role_bullets", "Role bullet regenerate"),
]


@pytest.mark.parametrize(("filename", "func", "why"), PAID_ENDPOINTS)
def test_documented_paid_endpoint_has_the_gate(filename: str, func: str, why: str) -> None:
    deps = _dependency_names(_function(_API / filename, func))
    assert "require_paid" in deps, (
        f"{filename}::{func} is documented as paid ({why}) but has no tier gate"
    )


def test_master_cv_compose_gates_in_the_body() -> None:
    """Master CV (re)compose is paid, but the gate sits in the body since PR
    15b: the first compose of a coach-configured slot is free (it replaces
    the CV coach_synthesis wrote before v7). The behaviour is pinned in
    tests/integration/test_coach_first_compose_pg.py; this pins the shape."""
    fn = _function(_API / "strategy.py", "compose_master_cv")
    src = ast.unparse(fn)
    assert "has_plan(account, *PAID_TIERS)" in src
    assert "coach_first_compose" in src
    assert "require_good_standing" in _dependency_names(fn)


def test_regenerate_bullets_also_gained_a_standing_check() -> None:
    """It had NEITHER a tier gate nor `require_good_standing` — the only
    LLM-spending endpoint in the product with no guard of any kind."""
    deps = _dependency_names(_function(_API / "career_base.py", "regenerate_role_bullets"))
    assert "require_paid" in deps


def test_reassessment_is_refused_for_free_accounts() -> None:
    """docs/14-pricing.md has always specified "Re-assessment: 0 per month" on
    free. Nothing enforced it, leaving the most expensive metered agent
    (`assessor`, $0.087-0.100/call) unbounded behind only a 30/hr burst cap."""
    import inspect

    from app.api import jobs

    src = inspect.getsource(jobs.assess)
    assert "is_free" in src, "re-assessment must be refused for free accounts"
    assert "402" in src


def test_retry_of_a_failed_first_assessment_is_not_paid_gated() -> None:
    """A first assessment that failed is not a re-assessment: the job add paid
    for it, and the failure message says "Click Retry". Free accounts must be
    able to retry it, or the job can never be assessed (2026-12-15)."""
    import inspect

    from app.api import jobs

    src = inspect.getsource(jobs.assess)
    assert 'j.assessment_status == "failed" and j.assessment_json is None' in src
    assert "is_free(account) and not retry_of_failed_first" in src


class TestPaidCoachContexts:
    def test_paid_contexts_are_a_subset_of_allowed_contexts(self) -> None:
        """A context must never be paid-gated without also being a valid one —
        otherwise the gate refers to something that can never be selected."""
        from app.api.coach import _ALLOWED_CONTEXTS, _PAID_CONTEXTS

        assert _PAID_CONTEXTS <= _ALLOWED_CONTEXTS

    def test_the_two_documented_paid_contexts_are_gated(self) -> None:
        """`/grow-here` and `/decide-offer`, per docs/14-pricing.md:242-251."""
        from app.api.coach import _PAID_CONTEXTS

        assert _PAID_CONTEXTS == {"promotion", "offer_decision"}

    def test_the_gate_is_at_session_creation(self) -> None:
        """Creation is the single point where a context is chosen; every later
        call reads it from the stored row. Gating anywhere else would need
        repeating on messaging, synthesis and close — three chances to miss one."""
        import inspect

        from app.api import coach

        src = inspect.getsource(coach.create_session)
        assert "_PAID_CONTEXTS" in src and "is_free" in src


def test_accounts_me_exposes_remaining_allowance() -> None:
    """The read helpers in quotas.py existed with zero callers, so a user could
    only discover a limit by hitting it. A limit nobody can see converts worse
    than one they can watch depleting — and it is the only route by which usage
    data becomes visible enough to calibrate the limits against."""
    from app.api.accounts import AccountMeOut

    assert "quotas" in AccountMeOut.model_fields
    assert "billing_exempt" in AccountMeOut.model_fields
