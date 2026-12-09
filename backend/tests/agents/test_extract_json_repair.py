"""`_extract_json(repair=True)`: the three JSON slips Sonnet 5.5 made in
coach summaries (Model lab batches 3781192d and 468b25a0, 2026-12-09) are
repaired with the words kept; anything else still raises, and callers that
do not opt in see no change."""
from __future__ import annotations

import logging

import pytest

from app.agents import LLMError, _extract_json

# Shapes taken from the real outputs (persona text shortened).
CONCAT = (
    '{"kind":"promotion","development_plan_md":"## Target\\n\\nThe gap your '
    'manager named is that "+"«I can\'t frame roadmap trade-offs»"+". This '
    'is the work.","milestones":[]}'
)
INNER_QUOTE = (
    '{"kind":"promotion","development_plan_md":"## Target\\nVuoi diventare '
    '"Direttore Operations in Fratelli Verdi entro un anno" e hai un piano.",'
    '"milestones":[]}'
)
INNER_QUOTE_COMMA = (
    '{"note":"Annika said "right now, she only sees me" when it breaks.","n":1}'
)
STRAY = (
    '{"kind":"negotiation","target_range":{"currency":"EUR","rationale_md":'
    '"check Glassdoor if you want a benchmark.","},"batna":{"strength":"weak"}}'
)


def test_string_concatenation_is_joined() -> None:
    out = _extract_json(CONCAT, repair=True)
    assert out["development_plan_md"] == (
        "## Target\n\nThe gap your manager named is that "
        "«I can't frame roadmap trade-offs». This is the work."
    )
    assert out["milestones"] == []


def test_unescaped_inner_quotes_are_kept_as_text() -> None:
    out = _extract_json(INNER_QUOTE, repair=True)
    assert out["development_plan_md"] == (
        '## Target\nVuoi diventare "Direttore Operations in Fratelli Verdi '
        'entro un anno" e hai un piano.'
    )
    assert _extract_json(INNER_QUOTE_COMMA, repair=True) == {
        "note": 'Annika said "right now, she only sees me" when it breaks.',
        "n": 1,
    }


def test_stray_comma_quote_before_brace_is_dropped() -> None:
    out = _extract_json(STRAY, repair=True)
    assert out["target_range"]["rationale_md"] == "check Glassdoor if you want a benchmark."
    assert out["batna"] == {"strength": "weak"}


def test_every_repair_is_logged(caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="app.agents"):
        _extract_json(CONCAT, repair=True)
    assert any(
        "repaired malformed JSON" in r.getMessage() and "string_concat" in r.getMessage()
        for r in caplog.records
    )


@pytest.mark.parametrize("text", [CONCAT, INNER_QUOTE, STRAY])
def test_without_opt_in_malformed_json_still_raises(text: str) -> None:
    with pytest.raises(LLMError, match="Invalid JSON"):
        _extract_json(text)


@pytest.mark.parametrize(
    "text",
    [
        '{"a": "x" "b": "y"}',  # missing comma between members
        '{"a": [1, 2,, 3]}',
        '{"a": "unterminated}',
    ],
)
def test_other_malformations_still_raise(text: str) -> None:
    with pytest.raises(LLMError, match="Invalid JSON"):
        _extract_json(text, repair=True)


def test_valid_json_is_untouched(caplog) -> None:
    text = '{"q": "she said \\"hi\\" + \\"bye\\"", "s": "a\\",\\"}"}'
    with caplog.at_level(logging.WARNING, logger="app.agents"):
        out = _extract_json(text, repair=True)
    assert out == {"q": 'she said "hi" + "bye"', "s": 'a","}'}
    assert not caplog.records
