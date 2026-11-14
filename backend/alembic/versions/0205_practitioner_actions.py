"""create practitioner_actions - next steps a coach sets for a client

Revision ID: 0205
Revises: 0204
Create Date: 2026-11-14

Coach features PR B3. After a session the coach writes one to three
concrete next steps. The client sees them on Home and marks each done or
dropped; the AI coach knows they exist and checks in on them between
sessions. Accountability between sessions is the struggle coaches name most
often, and this is what makes the AI coach an extension of the human one
rather than a second voice.

A separate table from `coach_commitments` (those are captured by the AI from
the client's own words, need a coach session, and allow one open row per
context). Design notes are in `app/models/practitioner_action.py`.

All three FKs are ON DELETE CASCADE: an action goes when its link, its
coach's account or its client's account goes.

Forward-only in production; downgrade drops the table for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0205"
down_revision: str | None = "0204"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "practitioner_actions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "link_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("practitioner_links.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "practitioner_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "client_account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("client_note", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open','done','dropped')", name="ck_practitioner_actions_status"
        ),
    )
    op.create_index(
        "ix_practitioner_actions_client_status",
        "practitioner_actions",
        ["client_account_id", "status"],
    )
    op.create_index("ix_practitioner_actions_link", "practitioner_actions", ["link_id"])


def downgrade() -> None:
    op.drop_index("ix_practitioner_actions_link", table_name="practitioner_actions")
    op.drop_index("ix_practitioner_actions_client_status", table_name="practitioner_actions")
    op.drop_table("practitioner_actions")
