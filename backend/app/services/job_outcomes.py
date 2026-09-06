"""Outcome vocabulary for jobs — who decided, and why (plan Step 1, 2026-09-06).

Pure module, no DB, so the pairing rules are unit-testable and shared by
the two write paths (`PATCH /jobs/{id}/status` and `PATCH /jobs/{id}/outcome`).
The frontend mirrors this table in `src/lib/outcomes.ts`; keep them in step.

Design point (owner, 2026-09-05): a role the candidate passed on after
reading the assessment and a role the employer rejected land in the same
Kanban column but are opposite signals. The reason records the decider.
"""

from __future__ import annotations

from typing import Literal, get_args

OutcomeReason = Literal[
    "passed",  # rejected column, candidate decided: read the assessment, chose not to apply
    "withdrew",  # rejected column, candidate decided: applied, then pulled out
    "no_reply",  # rejected column, employer decided (silence)
    "after_cv",  # rejected column, employer decided at screening
    "after_interview",  # rejected column, employer decided after interviewing
    "accepted",  # offer column
    "declined",  # offer column
]
PassDriver = Literal["fit", "compensation", "location", "energy", "timing", "other"]

OUTCOME_REASONS: tuple[str, ...] = get_args(OutcomeReason)
PASS_DRIVERS: tuple[str, ...] = get_args(PassDriver)

TERMINAL_STATUSES: frozenset[str] = frozenset({"rejected", "offer"})

# Which reasons a status admits. Order matters: it is the default chip
# order when no previous status is known.
REASONS_FOR_STATUS: dict[str, tuple[str, ...]] = {
    "rejected": ("passed", "withdrew", "no_reply", "after_cv", "after_interview"),
    "offer": ("accepted", "declined"),
}

# The reason a transition most likely means, so the chip row can lead with
# it: To assess → Closed is almost always a pass; Applied → Closed is
# almost always silence; Interview → Closed is a decision after interview.
_DEFAULT_BY_TRANSITION: dict[tuple[str, str], str] = {
    ("to_assess", "rejected"): "passed",
    ("applied", "rejected"): "no_reply",
    ("interview", "rejected"): "after_interview",
    # An offer that ends in the Closed column is the candidate pulling out
    # (a declined offer stays in Offer as `declined`).
    ("offer", "rejected"): "withdrew",
}

# Candidate-decided vs employer-decided, for aggregates (Step 4) and the
# Closed view's grouping.
CANDIDATE_DECIDED: frozenset[str] = frozenset({"passed", "withdrew", "declined"})
EMPLOYER_DECIDED: frozenset[str] = frozenset({"no_reply", "after_cv", "after_interview"})


def is_terminal(status: str) -> bool:
    return status in TERMINAL_STATUSES


def default_reason(prev_status: str | None, new_status: str) -> str | None:
    """The reason to lead the chip row with for a given transition.

    Returns None for non-terminal targets. Unknown previous statuses fall
    back to the first reason the target admits.
    """
    if not is_terminal(new_status):
        return None
    if prev_status is not None:
        hit = _DEFAULT_BY_TRANSITION.get((prev_status, new_status))
        if hit is not None:
            return hit
    return REASONS_FOR_STATUS[new_status][0]


def reasons_for(status: str, prev_status: str | None = None) -> tuple[str, ...]:
    """Reasons a status admits, with the transition's default first."""
    base = REASONS_FOR_STATUS.get(status, ())
    lead = default_reason(prev_status, status)
    if lead is None or lead not in base:
        return base
    return (lead, *tuple(r for r in base if r != lead))


def validate_outcome(
    status: str, reason: str | None, pass_driver: str | None
) -> str | None:
    """Return a human-readable problem, or None when the triple is coherent.

    Rules:
    - a reason is optional; None with any status is fine (the driver must be
      None too — a driver without a reason is meaningless);
    - `passed` / `withdrew` / `no_reply` / `after_cv` / `after_interview`
      only with `rejected`; `accepted` / `declined` only with `offer`;
    - `pass_driver` only with `passed`.
    """
    if reason is None:
        if pass_driver is not None:
            return "A pass driver needs an outcome reason of 'passed'."
        return None
    if reason not in OUTCOME_REASONS:
        return f"Unknown outcome reason '{reason}'."
    allowed = REASONS_FOR_STATUS.get(status, ())
    if reason not in allowed:
        return f"Outcome '{reason}' does not apply to status '{status}'."
    if pass_driver is not None:
        if pass_driver not in PASS_DRIVERS:
            return f"Unknown pass driver '{pass_driver}'."
        if reason != "passed":
            return "A pass driver only applies when the outcome is 'passed'."
    return None
