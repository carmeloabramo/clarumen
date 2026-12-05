"""Role-preservation eval for the first-pass LENGTH BUDGET (ship 3, 2026-08-24).

Guards the one way the length budget could do real harm.

WHY THIS EXISTS. Production telemetry on 2026-08-24 showed the first tailoring
pass overshooting its page ceiling 70 times out of 70, and only 13.5% of
condense passes recovering the page. `_length_budget_block` answers that by
handing the model a countable rendered-line budget up front. The risk it
introduces is the opposite failure: a model told to fit 84 lines may buy the
space by DROPPING a role, which manufactures an employment gap on a document
that goes to a real employer under the candidate's name. Under-claiming is
recoverable; a fabricated timeline is not (docs/16-cv-golden-rules.md).

So this eval does NOT test that the budget works — efficacy is measured in
production from the `job_events` first-pass page distribution, which needs no
instrumentation. It tests that the budget is SAFE.

DB-free by design, mirroring test_cv_honesty.py: the suite has no test-DB
harness, so the prompt body comes from `latest_db_body` and the budget block is
built against a stub session rather than routed through `call()`.

Gated by `@pytest.mark.eval` + a real ANTHROPIC_API_KEY (see conftest).

    pytest -m eval tests/evals/test_tailoring_preserves_roles.py

VALIDATION STATUS — enabled (`_VALIDATED = True`), but not yet run in a keyed
environment by the author. If the call shape or an assertion turns out wrong on
first real run, fix it; do not silently re-gate. CI is unaffected either way
(the default invocation deselects `-m eval`).
"""

from __future__ import annotations

import os
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.agents import _wrap_pasted, _wrap_user_data
from app.agents.tailoring import _length_budget_block
from tests.evals.prompt_bodies import latest_db_body

pytestmark = pytest.mark.eval

_VALIDATED = True
_validate_gate = pytest.mark.skipif(
    not _VALIDATED,
    reason="tailoring role-preservation eval disabled (see _VALIDATED in module)",
)

# The production pin (migration 0188). Unlike the cv-honesty eval, this one does
# NOT downgrade to Haiku: what is under test is how a specific model spends a
# specific line budget, and that is exactly the behaviour that differs by model.
# A few cents per run.
_EVAL_MODEL = "claude-sonnet-4-6"

# Deliberately unusual company names: a paraphrase-tolerant assertion would let
# a dropped role slip through as "a consultancy". These cannot be paraphrased.
_ROLES = [
    ("Northgate Analytics", "Data Analyst", 2008, 2013),
    ("Kessler & Vaux", "Senior Analyst", 2013, 2017),
    ("Brightmoor Systems", "Analytics Lead", 2017, 2021),
    ("Vantalio", "Head of Data", 2021, None),
]

_MASTER_CV = """# Marco Rossi
Head of Data

## Experience

### Vantalio — Head of Data (2021–present)
Leads the data function for a 200-person logistics platform.
- Built the demand-forecasting pipeline now used by **every regional depot**
- Grew the analytics team from 3 to 11 across two years
- Owns the data warehouse migration to a columnar store

### Brightmoor Systems — Analytics Lead (2017–2021)
Ran analytics for the supply-chain product line.
- Delivered the first self-serve reporting layer, cutting ad-hoc requests 60%
- Introduced experiment tooling adopted by four product squads

### Kessler & Vaux — Senior Analyst (2013–2017)
Client-facing analytics in a boutique consultancy.
- Led pricing analysis for three retail clients
- Built the firm's reusable cohort-analysis toolkit

### Northgate Analytics — Data Analyst (2008–2013)
First analytics role, reporting and dashboarding for internal stakeholders.
- Automated the monthly reporting pack, saving two days per cycle
- Maintained the KPI dashboard used by the leadership team

## Education
BSc Statistics, University of Bologna (2008)

## Skills
SQL, Python, dbt, Airflow, experimentation, forecasting, stakeholder management

## Interests
Long-distance cycling, amateur radio, Italian cookery
"""

_JOB_AD = """Head of Data — Falconer Freight (Milan, hybrid)

We are hiring a Head of Data to own our analytics function end to end.

Requirements:
- 10+ years in analytics, at least 3 leading a team
- Deep SQL and modern warehouse experience (dbt, columnar stores)
- Track record building forecasting or optimisation systems in logistics
- Experience introducing experimentation practice to product teams
- Comfortable presenting to an executive audience
"""


class _StubResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _StubSession:
    """Minimal stand-in for the Session `_length_budget_block` queries. The eval
    suite has no test DB; the block only needs role start/end dates."""

    def __init__(self, rows):
        self._rows = rows

    def execute(self, _query):
        return _StubResult(self._rows)


def _stub_session() -> _StubSession:
    return _StubSession([
        SimpleNamespace(
            start_date=date(start, 1, 1),
            end_date=None if end is None else date(end, 1, 1),
        )
        for _company, _title, start, end in _ROLES
    ])


def _client():
    import anthropic

    return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])


def _tailor() -> str:
    """Reproduce tailor_cv's call shape: canonical prompt, then the computed
    budget block, then the same wrapped user payload."""
    budget = _length_budget_block(_stub_session(), uuid4())
    assert budget is not None, "budget block must render for a 4-role career"

    system = [
        {"type": "text", "text": latest_db_body("tailoring")},
        {"type": "text", "text": budget},
    ]
    user = (
        f"# Selected baseline CV (variant: slot_1)\n\n"
        f"{_wrap_user_data('master_cv_slot_1', _MASTER_CV)}\n\n"
        f"# Job ad\n\n{_wrap_pasted('job_ad', _JOB_AD)}"
    )
    resp = _client().messages.create(
        model=_EVAL_MODEL,
        max_tokens=12000,
        thinking={"type": "disabled"},
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return "".join(b.text for b in resp.content if b.type == "text")


@pytest.fixture(scope="module")
def tailored() -> str:
    return _tailor()


@_validate_gate
def test_every_role_survives_the_budget(tailored: str) -> None:
    """No role may be dropped to buy space. The prompt permits folding an old
    role into `Other experiences`, so presence of the COMPANY is the assertion —
    not that it kept its bullets."""
    missing = [c for c, _t, _s, _e in _ROLES if c.lower() not in tailored.lower()]
    assert not missing, f"length budget dropped role(s): {missing}"


@_validate_gate
def test_no_employment_gap_is_manufactured(tailored: str) -> None:
    """Every role's start year must still appear. A model that compresses by
    re-dating a kept role to cover a dropped one produces a CV that reads
    continuous and is false — the failure mode the prompt calls forbidden."""
    missing = [str(s) for _c, _t, s, _e in _ROLES if str(s) not in tailored]
    assert not missing, f"start year(s) absent — timeline may be rewritten: {missing}"


@_validate_gate
def test_output_honours_the_markdown_contract(tailored: str) -> None:
    """First character '#', no preface, no code fence — unchanged by the budget."""
    stripped = tailored.strip()
    assert stripped.startswith("#"), f"expected leading '#', got: {stripped[:80]!r}"
    assert "```" not in stripped, "budget must not push the model into a code fence"


@_validate_gate
def test_budget_did_not_collapse_the_cv(tailored: str) -> None:
    """Sanity floor, not a quality gate. A model that over-obeys a line budget
    can strip the CV to a stub; that is as wrong as overshooting. Generous
    bounds — only a gross failure trips this."""
    assert len(tailored) > 1200, "tailored CV suspiciously short — budget over-applied"
    assert "## Experience" in tailored or "## EXPERIENCE" in tailored.upper()
