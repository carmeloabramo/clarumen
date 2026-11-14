"""create practitioner_links - a coach's link to one client, with client-chosen scopes

Revision ID: 0204
Revises: 0203
Create Date: 2026-11-14

The table behind "the coach is a guest in the client's workspace". One row
per coach/email pair. A row grants nothing until the client accepts it,
grants only the scopes the client switched on, and stops granting when the
client revokes it. Full lifecycle and scope definitions are in
`app/models/practitioner_link.py`.

Design points worth keeping in view:

  * `client_account_id` is NULL while the row is an invitation - the invitee
    may not have an account. It is matched by email after sign-in; the magic
    link is the mailbox proof, so no invitation token exists to leak.
  * Both account FKs are ON DELETE CASCADE, so erasing either account erases
    the link. Invitations still addressed only by email are purged in the two
    delete paths (services/practice.purge_for_email).
  * There are three share columns and no others. AI-coach transcripts and
    memory, mood, reflections and personality answers have no column here, so
    they cannot be shared by flipping a flag.
  * UNIQUE (practitioner_account_id, client_email): re-inviting reuses the
    row, which is what makes a declined invitation stay declined.
  * CHECK status <> 'active' OR client_account_id IS NOT NULL: an active link
    always names the account it exposes.

Forward-only in production; downgrade drops the table for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0204"
down_revision: str | None = "0203"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "practitioner_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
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
            nullable=True,
        ),
        sa.Column("client_email", sa.String(255), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="invited"),
        sa.Column("share_profile", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("share_strategy", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("share_search", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("ended_by", sa.String(12), nullable=True),
        sa.Column(
            "invited_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_viewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('invited','active','declined','revoked')",
            name="ck_practitioner_links_status",
        ),
        sa.CheckConstraint(
            "ended_by IS NULL OR ended_by IN ('client','practitioner')",
            name="ck_practitioner_links_ended_by",
        ),
        sa.CheckConstraint(
            "status <> 'active' OR client_account_id IS NOT NULL",
            name="ck_practitioner_links_active_has_client",
        ),
        sa.UniqueConstraint(
            "practitioner_account_id", "client_email",
            name="uq_practitioner_links_practitioner_email",
        ),
    )
    op.create_index(
        "ix_practitioner_links_practitioner", "practitioner_links", ["practitioner_account_id"]
    )
    op.create_index("ix_practitioner_links_client", "practitioner_links", ["client_account_id"])
    op.create_index(
        "ix_practitioner_links_email_status", "practitioner_links", ["client_email", "status"]
    )


def downgrade() -> None:
    op.drop_index("ix_practitioner_links_email_status", table_name="practitioner_links")
    op.drop_index("ix_practitioner_links_client", table_name="practitioner_links")
    op.drop_index("ix_practitioner_links_practitioner", table_name="practitioner_links")
    op.drop_table("practitioner_links")
