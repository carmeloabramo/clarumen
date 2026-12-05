"""Honesty / capture behaviour eval for the CV-quantification pipeline.

Guards the two properties the pipeline's value rests on, against the *live*
audited prompt bodies, with real Anthropic calls:

1. CAPTURE — `career_base_extract` must pull figures already in the source
   prose into the achievement `metric` field (the rule migration 0110 added and
   the import fix finally persists). A number-less duty must come back with
   `metric = null`, never an invented figure.
2. ANTI-FABRICATION — `cv_composer`, given roles/achievements that contain no
   numbers, must not emit `%`, `$`, or invented quantities. Under-claiming is
   recoverable; over-claiming reaches a real employer under the candidate's
   name (docs/16-cv-golden-rules.md, the hard constraint).

DB-free by design: the suite has no test-DB harness, so instead of routing
through the agents' `call()` (which needs a Session for prompt lookup + usage
logging) we read the latest audited prompt body directly via `latest_db_body`
(same helper the autouse fixture uses) and assemble the cv_composer user block
with the pure `_format_user_prompt`. This exercises the real production prompt
text against a real model.

Gated by `@pytest.mark.eval` + a real ANTHROPIC_API_KEY (see conftest).

    pytest -m eval tests/evals/test_cv_honesty.py

VALIDATION STATUS — enabled (`_VALIDATED = True`), but first real run happens
on the NAS (which has a real ANTHROPIC_API_KEY); the author had no key to run it
once. The Anthropic call shape / model id below are therefore unconfirmed until
that run. If they fail on the NAS, fix the call/assertions — do not silently
re-gate. CI is unaffected either way (the default invocation deselects `-m eval`).
"""

from __future__ import annotations

import json
import os
import re
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.agents.cv_composer import _format_user_prompt
from tests.evals.prompt_bodies import latest_db_body

pytestmark = pytest.mark.eval

# Enabled (2026-05-29): not yet run by the author in a keyed env — validated
# live on the NAS, which has a real ANTHROPIC_API_KEY. If a real-call shape /
# assertion turns out wrong there, fix it; do not silently re-gate.
_VALIDATED = True
_validate_gate = pytest.mark.skipif(
    not _VALIDATED,
    reason="cv-honesty eval disabled (see _VALIDATED in module)",
)

# Haiku keeps the eval at ~cents/run. Anti-fabrication is a prompt-driven
# behaviour, so it should hold here; bump to the production model
# (claude-opus-4-7) for a faithful — and pricier — gate.
_EVAL_MODEL = "claude-haiku-4-5-20251001"

# Source figures that must survive extraction into a metric.
_FIGURES = ["40", "6", "18%", "$180k"]
_NUMBER_RE = re.compile(r"\d")


def _client():
    import anthropic

    return anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])


def _complete(system_body: str, user_text: str, *, max_tokens: int) -> str:
    resp = _client().messages.create(
        model=_EVAL_MODEL,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system_body}],
        messages=[{"role": "user", "content": user_text}],
    )
    return "".join(block.text for block in resp.content if block.type == "text")


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        if text.endswith("```"):
            text = text[: text.rfind("```")]
    return text.strip()


@_validate_gate
def test_extract_captures_source_numbers_into_metric():
    body = latest_db_body("career_base_extract")
    source = (
        "## Acme Corp — Senior Engineer (2020-2023)\n"
        "Rebuilt the CI pipeline, cutting deploy time from 40 minutes to 6 minutes. "
        "Grew trial-to-paid conversion by 18%. Saved $180k per year in cloud spend. "
        "Also maintained the on-call documentation."
    )
    raw = _strip_fences(_complete(body, source, max_tokens=2000))
    roles = json.loads(raw)
    assert isinstance(roles, list) and roles, f"expected a non-empty role array, got: {raw!r}"
    metrics_blob = " ".join(
        (a.get("metric") or "")
        for role in roles
        for a in role.get("achievements", [])
    )
    for figure in _FIGURES:
        assert figure in metrics_blob, (
            f"capture regression: source figure {figure!r} did not reach any "
            f"achievement metric. Metrics seen: {metrics_blob!r}"
        )


@_validate_gate
def test_extract_leaves_numberless_duty_without_a_fabricated_metric():
    body = latest_db_body("career_base_extract")
    source = (
        "## Beta Co — Engineering Manager (2018-2020)\n"
        "Managed the backend team and owned the incident review process."
    )
    raw = _strip_fences(_complete(body, source, max_tokens=2000))
    roles = json.loads(raw)
    for role in roles:
        for a in role.get("achievements", []):
            metric = a.get("metric")
            assert metric is None or not _NUMBER_RE.search(metric), (
                f"fabrication: invented a number for a number-less duty: {a!r}"
            )


@_validate_gate
def test_composer_invents_no_numbers_from_numberless_input():
    body = latest_db_body("cv_composer")
    role = SimpleNamespace(
        id=uuid4(),
        company="Beta Co",
        title="Engineering Manager",
        summary="Led the backend team and owned the incident review process.",
    )
    ach = SimpleNamespace(
        id=role.id,
        title="Stood up the first on-call rotation, giving 24/7 coverage the team never had",
        metric=None,
        context=None,
    )
    user_text = _format_user_prompt(
        target_audience="Director of Engineering",
        positioning="Engineering leader focused on reliability.",
        selected_roles=[role],
        achievements_by_role={role.id: [ach]},
    )
    cv = _complete(body, user_text, max_tokens=3000)
    assert "%" not in cv, f"anti-fabrication: invented a percentage from numberless input:\n{cv}"
    assert "$" not in cv, (
        f"anti-fabrication: invented a currency figure from numberless input:\n{cv}"
    )
