"""job outcomes — who decided, and the commitment check-in that closes the loop

Revision ID: 0201
Revises: 0200
Create Date: 2026-09-06

The first data migration of the compounding-loop plan (Step 1). Clarumen
captured evidence and patterns — Career Base, extractor proposals, memory
entries, syntheses — and held zero outcome data. `_strategy_context`
filters rejected jobs out of every pipeline summary, so the coach could
not see a rejection pattern even in aggregate, and
`coach_commitments.status = 'reviewed'` was in the CHECK constraint but
never written.

No new job statuses. `rejected` and `offer` stay the terminal columns; a
structured reason on the job records WHO decided, because a job the
candidate passed on after reading the assessment and a job the employer
rejected are opposite signals for calibration:

  jobs.outcome_reason
    rejected, candidate decided:  passed | withdrew
    rejected, employer decided:   no_reply | after_cv | after_interview
    offer:                        accepted | declined
  jobs.pass_driver     only meaningful with `passed` (fit | compensation |
                       location | energy | timing | other) — enforced in
                       Pydantic, not by a cross-column CHECK
  jobs.outcome_note    <= 200 chars, user-authored, passes injection_filter
  jobs.outcome_recorded_at

  coach_commitments.review_kind   done | partial | dropped
  coach_commitments.review_note   the candidate's own words

A reason is always optional — the status change never requires one. The
chips appear inside the moved card; ignoring them costs nothing.

Adding `withdrawn` / `ghosted` / `passed` as statuses would have touched
Kanban columns, filters, i18n, analytics and the pipeline block for no
extra signal. No partial unique index (the default suite runs on SQLite,
precedent in models/coach_commitment.py).

Forward-only in production; downgrade drops the six columns and the three
constraints for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0201"
down_revision: str | None = "0200"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OUTCOME_REASONS = (
    "passed",
    "withdrew",
    "no_reply",
    "after_cv",
    "after_interview",
    "accepted",
    "declined",
)
PASS_DRIVERS = ("fit", "compensation", "location", "energy", "timing", "other")
REVIEW_KINDS = ("done", "partial", "dropped")


def _in_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.add_column("jobs", sa.Column("outcome_reason", sa.String(20), nullable=True))
    op.add_column("jobs", sa.Column("pass_driver", sa.String(20), nullable=True))
    op.add_column("jobs", sa.Column("outcome_note", sa.Text(), nullable=True))
    op.add_column(
        "jobs",
        sa.Column("outcome_recorded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "jobs_outcome_reason_check",
        "jobs",
        f"outcome_reason IS NULL OR outcome_reason IN ({_in_list(OUTCOME_REASONS)})",
    )
    op.create_check_constraint(
        "jobs_pass_driver_check",
        "jobs",
        f"pass_driver IS NULL OR pass_driver IN ({_in_list(PASS_DRIVERS)})",
    )

    op.add_column(
        "coach_commitments", sa.Column("review_kind", sa.String(10), nullable=True)
    )
    op.add_column("coach_commitments", sa.Column("review_note", sa.Text(), nullable=True))
    op.create_check_constraint(
        "coach_commitments_review_kind_check",
        "coach_commitments",
        f"review_kind IS NULL OR review_kind IN ({_in_list(REVIEW_KINDS)})",
    )


def downgrade() -> None:
    op.drop_constraint(
        "coach_commitments_review_kind_check", "coach_commitments", type_="check"
    )
    op.drop_column("coach_commitments", "review_note")
    op.drop_column("coach_commitments", "review_kind")

    op.drop_constraint("jobs_pass_driver_check", "jobs", type_="check")
    op.drop_constraint("jobs_outcome_reason_check", "jobs", type_="check")
    op.drop_column("jobs", "outcome_recorded_at")
    op.drop_column("jobs", "outcome_note")
    op.drop_column("jobs", "pass_driver")
    op.drop_column("jobs", "outcome_reason")
