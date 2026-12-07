"""jobs.next_step_snoozed_until: hide a Home next step for a while

Revision ID: 0281
Revises: 0280
Create Date: 2026-12-07

Home "next steps" (services/next_steps.py) are computed on page load from job
state. "Done for now" on one sets this timestamp; the job yields no next step
until it passes. A status change clears it (api/jobs.py::update_status), so a
moved job is evaluated fresh. Nullable, no default, no backfill.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0281"
down_revision: str | None = "0280"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("next_step_snoozed_until", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("jobs", "next_step_snoozed_until")
