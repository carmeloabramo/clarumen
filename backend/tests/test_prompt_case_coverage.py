"""Coverage floor for prompt evals (Phase 2 of the eval-driven prompts plan,
docs/13-decisions.md 2026-12-09).

Every live prompt kind (`PROMPT_USAGE`) should be exercised by at least
`FLOOR` Model lab cases. A case exercises every kind whose body is in its
request (`model_lab_suite.kinds_exercised`), so a coach turn with
`context: promotion` counts for coach_system and coach_promotion_addendum.

`BELOW_FLOOR` is a ratchet, not an exemption list: it records how many cases
each under-covered kind has today. The test fails when
- a kind has fewer cases than its entry (coverage went down), or
- a listed kind has reached the floor (delete its entry), or
- a kind outside the list is below the floor (add cases, don't add an entry).
So the list can only shrink, and the numbers in it only grow.
"""

from __future__ import annotations

from collections import Counter

from app.services import model_lab_suite
from app.services.prompt_usage import PROMPT_USAGE

FLOOR = 5

BELOW_FLOOR: dict[str, int] = {
    "achievements_extract": 2,
    "career_brief_compose": 0,  # PR B: needs a case builder
    "coach_career_base_addendum": 1,
    "coach_commitment_extract": 2,
    "coach_extractor": 3,
    "coach_memory_compact_ops": 2,
    "coach_negotiation_addendum": 3,
    "coach_negotiation_synthesis": 2,
    "coach_offer_decision_addendum": 4,
    "coach_offer_decision_synthesis": 2,
    "coach_playback_addendum": 0,  # PR B: build_case does not add it yet
    "coach_promotion_addendum": 4,
    "coach_promotion_synthesis": 2,
    "coach_role_fit_addendum": 4,
    "coach_role_fit_synthesis": 2,
    "coach_session_wrapup": 2,
    "coach_synthesis": 2,
    "cover_letter": 4,
    "cv_composer": 2,
    "cv_provenance": 2,
    "enrich_clean": 4,
    "intent_classifier": 2,
    "interview_mock_feedback": 4,
    "interview_mock_questions": 2,
    "interview_prep": 2,
    "linkedin": 0,  # PR B: needs a case builder
    "linkedin_extract": 3,
    "memory_review": 0,  # PR B: needs a case builder
    "normalize_ad": 4,
    "profile_consolidate": 2,
    "role_summary_restructurer": 2,
}


def _counts() -> Counter[str]:
    return Counter(
        kind
        for case in model_lab_suite.load_suite().cases
        for kind in model_lab_suite.kinds_exercised(case)
    )


def test_every_live_kind_meets_the_floor_or_its_ratchet() -> None:
    counts = _counts()
    problems = []
    for kind in sorted(PROMPT_USAGE):
        n, ratchet = counts[kind], BELOW_FLOOR.get(kind)
        if ratchet is not None:
            if n < ratchet:
                problems.append(f"{kind}: {n} cases, ratchet says {ratchet} (coverage dropped)")
            elif n >= FLOOR:
                problems.append(f"{kind}: {n} cases, at the floor; delete its BELOW_FLOOR entry")
        elif n < FLOOR:
            problems.append(f"{kind}: {n} cases, floor is {FLOOR}; add cases")
    assert not problems, "\n".join(problems)


def test_ratchet_names_only_live_kinds() -> None:
    stale = sorted(set(BELOW_FLOOR) - set(PROMPT_USAGE))
    assert not stale, f"BELOW_FLOOR names retired kinds: {stale}"
