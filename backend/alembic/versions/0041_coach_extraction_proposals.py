"""coach extraction proposals + career_roles.user_edited_at

Revision ID: 0041
Revises: 0040
Create Date: 2026-05-15

Phase 1 of coach-driven enrichment. The coach was conversational-only —
chats never wrote back to career_roles, achievements, or positioning.
This adds the data layer for the extractor agent to propose changes
(Add/Refine/Remove bullets) that the user reviews per-item.

- coach_extraction_proposals: one row per proposed change. Status
  transitions pending → accepted | rejected | expired. Phase 1 only
  populates target_table = 'career_roles', field = 'summary_bullets';
  Phase 2 will reuse the same shape for achievements + positioning.
- career_roles.user_edited_at: bumped by manual edits (update_role,
  regenerate_role_bullets). Distinct from updated_at so the extractor's
  own writes don't defeat the 1h cooldown that demotes Refine/Remove
  proposals on recently-edited fields to soft suggestions. Backfilled
  to updated_at on existing rows so legacy roles don't all read as
  "fresh".

Forward-only. Downgrade reverses both.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "coach_extraction_proposals",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "coach_session_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("coach_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("target_table", sa.String(40), nullable=False),
        sa.Column("target_id", PG_UUID(as_uuid=True), nullable=False),
        sa.Column("field", sa.String(40), nullable=False),
        sa.Column("intent", sa.String(10), nullable=False),
        sa.Column("target_index", sa.Integer(), nullable=True),
        sa.Column("proposed_value", sa.Text(), nullable=True),
        sa.Column("previous_value", sa.Text(), nullable=True),
        sa.Column("source_message_index", sa.Integer(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column(
            "status", sa.String(10), nullable=False, server_default="pending"
        ),
        sa.Column(
            "soft_suggestion",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("resolved_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "intent IN ('add','refine','remove')",
            name="coach_extraction_proposals_intent_check",
        ),
        sa.CheckConstraint(
            "status IN ('pending','accepted','rejected','expired')",
            name="coach_extraction_proposals_status_check",
        ),
    )
    op.create_index(
        "ix_coach_extraction_proposals_account_status",
        "coach_extraction_proposals",
        ["account_id", "status"],
    )
    op.create_index(
        "ix_coach_extraction_proposals_session",
        "coach_extraction_proposals",
        ["coach_session_id"],
    )

    op.add_column(
        "career_roles",
        sa.Column("user_edited_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    # Backfill so existing rows don't all look "fresh" (within cooldown
    # window) on day one. Using updated_at is a reasonable approximation
    # of "last manual touch" for rows that pre-date the new column.
    op.execute("UPDATE career_roles SET user_edited_at = updated_at")


def downgrade() -> None:
    op.drop_column("career_roles", "user_edited_at")
    op.drop_index(
        "ix_coach_extraction_proposals_session",
        table_name="coach_extraction_proposals",
    )
    op.drop_index(
        "ix_coach_extraction_proposals_account_status",
        table_name="coach_extraction_proposals",
    )
    op.drop_table("coach_extraction_proposals")
