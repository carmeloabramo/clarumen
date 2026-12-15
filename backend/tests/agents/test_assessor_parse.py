"""`assessor.parse_assessment`: the assessor reply shapes that failed job
f63f37fc on 2026-12-15 (and two replies on 2026-12-11) are recovered, and a
reply that still doesn't match the schema raises so `call_json` retries."""
from __future__ import annotations

import json

import pytest

from app.agents import LLMError, _extract_json
from app.agents.assessor import AssessmentSchemaError, parse_assessment

OVERALL = {
    "fit_score": 6,
    "tier": "B",
    "recommended_cv_slot": "slot_1",
    "apply_recommendation": "stretch",
    "headline": "Strong strategy depth, but the data-centre domain is new to you.",
    "rationale": "One.\n\nTwo.\n\nThree.",
}
MATCH = {
    "requirement": "Sales strategy",
    "strength": "strong",
    "evidence": [{"source": "slot_1", "quote": "Led {GTM} [plan]", "talking_point": "x"}],
}
GAP = {"requirement": "Big Data", "severity": "soft", "what_is_missing": "y", "mitigation": "z"}
SIGNALS = ["The wording 'highly technical individual' suggests unclear scope."]


def _good() -> dict:
    return {
        "overall": dict(OVERALL),
        "matches": [dict(MATCH)],
        "gaps": [dict(GAP)],
        "hidden_signals": list(SIGNALS),
        "energy_alignment": "medium",
    }


def test_valid_reply_is_returned_unchanged() -> None:
    assert parse_assessment(json.dumps(_good())) == _good()


@pytest.mark.parametrize(
    ("drop", "keep"),
    [
        # `overall` never closed: every later key lands inside it.
        ('Three."}, "matches"', 'Three.", "matches"'),
        # The last match and the matches list never closed: gaps,
        # hidden_signals and energy_alignment land inside the match.
        ('"talking_point": "x"}]}], "gaps"', '"talking_point": "x"}], "gaps"'),
    ],
)
def test_reply_ending_with_open_object_is_recovered(drop: str, keep: str) -> None:
    """The 2026-12-11 / 2026-12-15 failure: the reply ends with a container
    still open, so the parser fails at the very last character."""
    broken = json.dumps(_good()).replace(drop, keep, 1)
    assert broken != json.dumps(_good())
    with pytest.raises(LLMError, match="Invalid JSON") as exc:
        _extract_json(broken)
    assert exc.value.__cause__.pos == len(broken)
    assert parse_assessment(broken) == _good()


def test_keys_nested_in_overall_are_lifted() -> None:
    data = _good()
    data["overall"]["energy_alignment"] = data.pop("energy_alignment")
    assert parse_assessment(json.dumps(data)) == _good()


def test_schema_invalid_raises_llm_error_so_call_json_retries() -> None:
    data = _good()
    del data["energy_alignment"]
    with pytest.raises(AssessmentSchemaError):
        parse_assessment(json.dumps(data))
    assert issubclass(AssessmentSchemaError, LLMError)


def test_unclosed_repair_is_opt_in() -> None:
    text = '{"a": {"b": 1}'
    with pytest.raises(LLMError):
        _extract_json(text, repair=True)
    assert _extract_json(text, repair=True, close_open=True) == {"a": {"b": 1}}
