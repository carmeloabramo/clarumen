"""profile preferences: user-confirmed constraints every agent reads

Revision ID: 0227
Revises: 0226
Create Date: 2026-12-05

Why
---
Coach memory is read only by the coach. A user who tells the coach "I won't
relocate" or "British spelling, please" still gets a CV, cover letter or
job-fit score that ignores it unless they also typed it into the Career Base.

`profile_preferences` is a third layer next to `_core` and per-context memory:
short constraints and preferences. Only rows the user CONFIRMED reach the
shared strategy block (`agents._strategy_context`), which every generation
agent reads: tailoring, cover letter, job fit, interview prep, LinkedIn, the
coach itself. Suggestions (from the nightly pass, a later migration) wait in
`suggested` until the user confirms or dismisses them (owner decision
2026-12-05: preferences reach CVs and job fit only when the user confirms
each one).

Dismissed rows are kept for 90 days so the nightly pass does not suggest the
same thing again, then swept.

Rollout
-------
New table only.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0227"
down_revision = "0226"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "profile_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("origin", sa.String(12), nullable=False),
        # Source chips: [{"kind": "job_outcome", "id": "...", "label": "..."}].
        sa.Column(
            "evidence",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('suggested','confirmed','dismissed')",
            name="profile_preferences_status_check",
        ),
        sa.CheckConstraint(
            "origin IN ('user','nightly','coach')",
            name="profile_preferences_origin_check",
        ),
    )
    op.create_index(
        "ix_profile_preferences_account_status",
        "profile_preferences",
        ["account_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_profile_preferences_account_status", table_name="profile_preferences")
    op.drop_table("profile_preferences")
