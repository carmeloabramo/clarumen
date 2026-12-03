"""pay survey: would you want matched jobs?

Revision ID: 0211
Revises: 0210
Create Date: 2026-12-03

Adds an optional second answer to the beta "would you pay?" survey
(`pay_survey_responses`, migration 0209): whether the tester would want
Clarumen to find matching jobs for them. Demand test before building any
job feed (see the 2026-12-03 job-sourcing ADR in docs/13-decisions.md).
NULL = not answered. Forward-only in production; downgrade drops the column
for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0211"
down_revision: str | None = "0210"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "pay_survey_responses",
        sa.Column("wants_job_matches", sa.String(8), nullable=True),
    )
    op.create_check_constraint(
        "ck_pay_survey_wants_job_matches",
        "pay_survey_responses",
        "wants_job_matches IS NULL OR wants_job_matches IN ('yes', 'maybe', 'no')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_pay_survey_wants_job_matches", "pay_survey_responses", type_="check"
    )
    op.drop_column("pay_survey_responses", "wants_job_matches")
