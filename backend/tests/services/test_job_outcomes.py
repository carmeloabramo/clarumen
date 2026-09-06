"""Pure-logic guards on the outcome vocabulary (plan Step 1, migration 0201).

`services/job_outcomes.py` is the one table both write paths share
(`PATCH /jobs/{id}/status` and `PATCH /jobs/{id}/outcome`) and the one the
frontend mirrors in `src/lib/outcomes.ts`. These pin the pairing rules so a
reason can never land on the wrong column, and the transition defaults so
the chip row leads with the right guess.
"""

from __future__ import annotations

from typing import get_args

from app.services.job_outcomes import (
    CANDIDATE_DECIDED,
    EMPLOYER_DECIDED,
    OUTCOME_REASONS,
    PASS_DRIVERS,
    REASONS_FOR_STATUS,
    OutcomeReason,
    PassDriver,
    default_reason,
    is_terminal,
    reasons_for,
    validate_outcome,
)

# ── vocabulary ───────────────────────────────────────────────────────────────


def test_reasons_for_status_covers_every_literal_exactly_once() -> None:
    listed = [r for reasons in REASONS_FOR_STATUS.values() for r in reasons]
    assert sorted(listed) == sorted(get_args(OutcomeReason))
    assert len(listed) == len(set(listed))


def test_literals_and_tuples_agree() -> None:
    assert OUTCOME_REASONS == get_args(OutcomeReason)
    assert PASS_DRIVERS == get_args(PassDriver)


def test_decider_partition_is_complete_for_rejected() -> None:
    rejected = set(REASONS_FOR_STATUS["rejected"])
    assert rejected == (CANDIDATE_DECIDED | EMPLOYER_DECIDED) & rejected
    assert not (CANDIDATE_DECIDED & EMPLOYER_DECIDED)


def test_terminal_statuses() -> None:
    assert is_terminal("rejected") and is_terminal("offer")
    for s in ("to_assess", "applied", "interview"):
        assert not is_terminal(s)


# ── validate_outcome ─────────────────────────────────────────────────────────


def test_no_reason_is_always_fine() -> None:
    for status in ("to_assess", "applied", "interview", "offer", "rejected"):
        assert validate_outcome(status, None, None) is None


def test_every_rejected_reason_only_with_rejected() -> None:
    for reason in REASONS_FOR_STATUS["rejected"]:
        assert validate_outcome("rejected", reason, None) is None
        for other in ("to_assess", "applied", "interview", "offer"):
            assert validate_outcome(other, reason, None) is not None


def test_every_offer_reason_only_with_offer() -> None:
    for reason in REASONS_FOR_STATUS["offer"]:
        assert validate_outcome("offer", reason, None) is None
        for other in ("to_assess", "applied", "interview", "rejected"):
            assert validate_outcome(other, reason, None) is not None


def test_pass_driver_only_with_passed() -> None:
    for driver in PASS_DRIVERS:
        assert validate_outcome("rejected", "passed", driver) is None
    assert validate_outcome("rejected", "withdrew", "fit") is not None
    assert validate_outcome("offer", "declined", "fit") is not None
    assert validate_outcome("rejected", None, "fit") is not None, (
        "a driver without a reason is meaningless"
    )


def test_unknown_values_are_named_in_the_message() -> None:
    assert "bogus" in (validate_outcome("rejected", "bogus", None) or "")
    assert "nope" in (validate_outcome("rejected", "passed", "nope") or "")


# ── default_reason / reasons_for ─────────────────────────────────────────────


def test_default_reason_table() -> None:
    assert default_reason("to_assess", "rejected") == "passed"
    assert default_reason("applied", "rejected") == "no_reply"
    assert default_reason("interview", "rejected") == "after_interview"
    assert default_reason("offer", "rejected") == "withdrew"
    assert default_reason("interview", "offer") == "accepted"
    assert default_reason(None, "rejected") == "passed"
    assert default_reason("applied", "interview") is None


def test_reasons_for_leads_with_the_default_and_keeps_the_rest() -> None:
    assert reasons_for("rejected", "applied")[0] == "no_reply"
    assert set(reasons_for("rejected", "applied")) == set(REASONS_FOR_STATUS["rejected"])
    assert reasons_for("rejected", "interview")[0] == "after_interview"
    assert reasons_for("offer", None) == ("accepted", "declined")
    assert reasons_for("applied") == ()


def test_default_never_returns_a_reason_the_status_rejects() -> None:
    for prev in ("to_assess", "applied", "interview", "offer", "rejected", None):
        for new in ("rejected", "offer"):
            d = default_reason(prev, new)
            assert d in REASONS_FOR_STATUS[new]
