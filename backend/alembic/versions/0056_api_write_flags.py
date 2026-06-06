"""api_write_flags table for injection-pattern flag-don't-block moderation queue

Revision ID: 0056
Revises: 0055
Create Date: 2026-05-17

Pre-launch audit Round 1 #2 — the last open P0 from the five-lens audit.
Defense-in-depth on the E2 (Career Base injection) vector. The data
envelope shipped in 0054 already mitigates at the LLM boundary; this
migration adds a second gate at the API write boundary: pattern-scan
persisted free-text fields for the obvious injection markers and
flag-don't-block. Write succeeds; flag row lands here; admin triages
in /admin/moderation.

`account_id` uses ON DELETE RESTRICT (not CASCADE like agent_refusals).
Rationale: a deleted account's flag history is the most relevant
artefact for any subsequent investigation; cascading away on delete
loses the audit trail we built the table for. Revisit if GDPR DPIA
disagrees.

Status discriminator: NULL = unreviewed (default), 'reviewed' /
'dismissed' / 'escalated' once an admin has triaged. `reviewed_by`
points back to accounts(id) (the admin) — ON DELETE SET NULL so an
admin's departure doesn't lose the row.

Forward-only in production per docs/12-cloud-migration-checklist.md.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0056"
down_revision: str | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "api_write_flags",
        sa.Column(
            "id",
            PG_UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "account_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("field_name", sa.Text(), nullable=False),
        sa.Column("raw_value", sa.Text(), nullable=False),
        sa.Column("matched_pattern", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "reviewed_by",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IS NULL OR status IN ('reviewed','dismissed','escalated')",
            name="api_write_flags_status_check",
        ),
    )
    op.create_index(
        "ix_api_write_flags_account_id",
        "api_write_flags",
        ["account_id"],
    )
    op.create_index(
        "ix_api_write_flags_status",
        "api_write_flags",
        ["status"],
    )
    op.create_index(
        "ix_api_write_flags_created_at",
        "api_write_flags",
        [sa.text("created_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_api_write_flags_created_at", table_name="api_write_flags")
    op.drop_index("ix_api_write_flags_status", table_name="api_write_flags")
    op.drop_index("ix_api_write_flags_account_id", table_name="api_write_flags")
    op.drop_table("api_write_flags")
