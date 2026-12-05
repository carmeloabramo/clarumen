"""profile signals: a ledger every tab writes to, plus the learning switch

Revision ID: 0226
Revises: 0225
Create Date: 2026-12-05

Why
---
Only coach sessions ever wrote lasting memory. Job outcomes, mock-interview
gaps, assessment gaps, edits to tailored CVs and cover letters, and dismissed
coach suggestions were read live into prompts at best and never learned from,
which undercut the product's core promise that every tab feeds one profile
(owner, 2026-12-05).

`profile_signals` is the cheap half of that loop: each feature writes a small
deterministic row when something worth learning from happens, with no LLM at
write time. A nightly consolidation pass (a later migration) reads unconsumed
rows, turns them into memory edits and suggestions the user confirms, and sets
`consumed_at`.

`accounts.profile_learning_enabled` is the single off switch the purpose-
limitation note in the memory review asked for. On by default (owner decision
2026-12-05). Turning it off deletes the account's unconsumed signals.

Rollout
-------
New table plus a defaulted column, so old instances keep working.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0226"
down_revision = "0225"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "profile_learning_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.create_table(
        "profile_signals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source", sa.String(30), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
    )
    # The nightly pass reads "unconsumed rows for this account, oldest first".
    op.create_index(
        "ix_profile_signals_pending",
        "profile_signals",
        ["account_id", "created_at"],
        postgresql_where=sa.text("consumed_at IS NULL"),
    )
    # Edit signals are coalesced per document: one pending row per
    # (account, kind, source_id) that later saves update in place.
    op.create_index(
        "ix_profile_signals_source",
        "profile_signals",
        ["account_id", "kind", "source_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_profile_signals_source", table_name="profile_signals")
    op.drop_index("ix_profile_signals_pending", table_name="profile_signals")
    op.drop_table("profile_signals")
    op.drop_column("accounts", "profile_learning_enabled")
