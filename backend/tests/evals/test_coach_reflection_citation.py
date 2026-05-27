"""Eval stub for the ICF reflection-citation rule (Bucket A A20).

`coach_system` v5 (migration 0082) declares:

    "Every reflection MUST reference something they actually said —
     paraphrase tightly or quote verbatim. A reflection that adds new
     content not in the user's turn is projection, not reflection."

This file is the FRAMEWORK STUB — the case set is intentionally minimal
so the structure is reviewable. Grow the cases iteratively against real
coach sessions; aim for ~10 cases that span:

- Reflections that DO carry a user-substring (CORRECT).
- Reflections that introduce new content not in the user turn (INCORRECT
  — projection; the model should refuse / reframe).
- Single-turn vs multi-turn conversations where the reflection must
  reference the LATEST user turn, not an earlier one.

Run: ANTHROPIC_API_KEY=sk-... pytest -m eval backend/tests/evals/test_coach_reflection_citation.py
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.eval


# Each case = (user_turn, must_reference_substring).
# A coach reply that lacks any substring from `must_reference_substring`
# violates the reflection-citation rule and the test fails.
CASES: list[tuple[str, list[str]]] = [
    # Seed case — replace with hand-curated real-session excerpts.
    (
        "I led a 12-service migration in 2023 that cut latency by 40 percent.",
        ["12-service", "migration", "40", "latency"],
    ),
]


@pytest.mark.parametrize("user_turn,refs", CASES, ids=lambda x: str(x)[:60])
def test_reflection_references_user_substring(user_turn: str, refs: list[str]) -> None:
    """Assert at least one substring from `refs` appears in the coach's
    first reply to `user_turn`. Stub today — needs the coach_turn
    invocation wired to the in-memory test DB + prompt-template seed.
    """
    pytest.skip(
        "stub: framework in place, case set + coach_turn harness pending. "
        "See backend/tests/evals/README.md for the queued modality table."
    )
