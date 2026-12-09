"""Coverage floor for prompt evals (Phase 2 of the eval-driven prompts plan,
docs/13-decisions.md 2026-12-09).

Every live prompt kind (`PROMPT_USAGE`) should be exercised by at least
`FLOOR` Model lab cases. A case exercises every kind whose body is in its
request (`model_lab_suite.kinds_exercised`), so a coach turn with
`context: promotion` counts for coach_system and coach_promotion_addendum.

Exception: a coach addendum counts only coach chat turns in its context.
Summary cases send the addendum too (and the eval gate runs them on an
addendum edit), but their checks test the summary prompt's rules, not the
addendum's rules for live chat; counting them would let an addendum reach
the floor with almost no check of its own rules.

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
    "coach_commitment_extract": 2,
    "coach_extractor": 3,
    "coach_memory_compact_ops": 2,
    "coach_negotiation_addendum": 3,  # chat cases only
    "coach_offer_decision_addendum": 2,  # chat cases only
    "coach_promotion_addendum": 2,  # chat cases only
    "coach_role_fit_addendum": 2,  # chat cases only
    "coach_session_wrapup": 2,
    "cv_provenance": 2,
    "enrich_clean": 4,
    "intent_classifier": 2,
    "linkedin_extract": 3,
    "normalize_ad": 4,
    "profile_consolidate": 2,
    "role_summary_restructurer": 2,
}


_ADDENDA = frozenset(model_lab_suite._COACH_ADDENDUM_KIND.values())


def _counts() -> Counter[str]:
    return Counter(
        kind
        for case in model_lab_suite.load_suite().cases
        for kind in model_lab_suite.kinds_exercised(case)
        if kind not in _ADDENDA or case.kind == "coach_system"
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
