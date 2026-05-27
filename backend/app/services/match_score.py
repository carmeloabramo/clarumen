"""Numeric ATS match score derivation (Bucket B B24).

Closes the "users expect a number" gap from the May 26 competitive feature
audit (Lens 7): Teal and Rezi both ship a numeric match score on every job
card; Clarumen's letter tier (A/B/C) is honest but invisible as a sortable
quantity. This helper turns the existing `assessment_json` payload into a
deterministic 0-100 integer.

**Pure function, no LLM call** — the score is derived from data the assessor
agent already wrote. Recomputing on every render is cheap; storing it would
introduce a second source of truth that could drift when prompt audits
change the assessor's calibration.

Formula:

    score = fit_score × 10                  (base, 10-100)
          + 5 if energy_alignment == "high"
          - 5 if energy_alignment == "low"
          - 10 per blocker gap
          - 3  per soft gap
                                            (nice_to_have gaps no penalty)

Clamped to ``[0, 100]``.

Returns ``None`` when the assessment payload is missing, malformed, or the
``fit_score`` field is out of the documented 1-10 range. The caller renders
"—" or the letter tier alone in that case; never invents a number.

Score-to-band mapping (purely advisory — bands not exposed by this helper;
the frontend chooses how to colour the badge):

    90-100  exceptional
    75-89   strong
    60-74   solid
    45-59   stretch
     0-44   skip
"""
from __future__ import annotations

from typing import Any


def compute_match_score(assessment_json: dict[str, Any] | None) -> int | None:
    """Derive a 0-100 integer match score from an assessor payload.

    Returns ``None`` on missing / malformed input or when ``fit_score`` is
    out of the documented 1-10 range. Defensive against schema drift —
    every field is type-checked before use.
    """
    if not isinstance(assessment_json, dict):
        return None

    overall = assessment_json.get("overall")
    if not isinstance(overall, dict):
        return None

    fit = overall.get("fit_score")
    if not isinstance(fit, int) or not (1 <= fit <= 10):
        return None

    score = fit * 10

    energy = assessment_json.get("energy_alignment")
    if energy == "high":
        score += 5
    elif energy == "low":
        score -= 5

    gaps = assessment_json.get("gaps")
    if isinstance(gaps, list):
        for g in gaps:
            if not isinstance(g, dict):
                continue
            sev = g.get("severity")
            if sev == "blocker":
                score -= 10
            elif sev == "soft":
                score -= 3
            # nice_to_have: no penalty by design

    return max(0, min(100, score))
