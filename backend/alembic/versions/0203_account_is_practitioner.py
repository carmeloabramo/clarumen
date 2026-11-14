"""add accounts.is_practitioner - marks a human career coach

Revision ID: 0203
Revises: 0202
Create Date: 2026-11-14

First of two migrations for the coach-client link (PR B1 of the pre-launch
plan). A coach is an ordinary account with this flag set by an admin from
/admin/accounts; it unlocks the /practice surface (client roster, invites)
and nothing else. There is deliberately no organisation, seat or billing
model yet - that is deferred until the first paying coach (see the
2026-11-14 ADR in docs/13-decisions.md).

"Practitioner", not "coach": `coach_*` already names the AI coach's tables
and endpoints throughout the codebase.

NOT NULL with server default false, so every existing account reads as "not
a coach" with no backfill.

Forward-only in production; downgrade drops the column for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0203"
down_revision: str | None = "0202"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "is_practitioner", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )


def downgrade() -> None:
    op.drop_column("accounts", "is_practitioner")
