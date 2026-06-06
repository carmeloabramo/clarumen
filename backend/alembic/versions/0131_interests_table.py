"""interests table + migrate from accounts.interests array

Revision ID: 0131
Revises: 0130
Create Date: 2026-05-31

Moves interests from `accounts.interests TEXT[]` (added in 0125) to a
dedicated per-item table mirroring `volunteering` / `publications` /
`patents`. Each row holds one interest as free text (up to 500 chars)
so entries can be full sentences without comma collisions.

Upgrade:
  1. Create `interests` table + index on `account_id`.
  2. Copy each non-empty tag in `accounts.interests` to its own row,
     preserving insertion order via `unnest WITH ORDINALITY`.
  3. Drop `accounts.interests`.

Downgrade:
  1. Re-add `accounts.interests TEXT[] NOT NULL DEFAULT '{}'`.
  2. Re-populate from the table via `array_agg(text ORDER BY created_at)` —
     the upgrade seeds `created_at` with a per-ordinality microsecond offset
     so rows from the same array never share a timestamp, making the
     round-trip order-deterministic rather than best-effort.
  3. Drop the table + index.

`gen_random_uuid()` is provided by Postgres 13+; no `pgcrypto` extension
required. The data-copy step is a single statement so a 0-row accounts
table also "succeeds" trivially.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0131"
down_revision: str | None = "0130"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "interests",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            PG_UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("text", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_interests_account_id", "interests", ["account_id"])

    # Copy existing interests arrays into per-item rows. WITH ORDINALITY
    # exposes the array index as `ord`; we add (ord * 1 microsecond) to
    # `created_at` so two rows from the same array never share a timestamp.
    # Without this offset, a single-statement bulk INSERT would land every
    # row at the same `now()` and the downgrade's `array_agg ORDER BY
    # created_at` would be non-deterministic among ties. With it, the
    # column → table → column round-trip is order-preserving. Empty /
    # whitespace-only entries are filtered to avoid creating useless rows.
    op.execute(
        """
        INSERT INTO interests (id, account_id, text, created_at, updated_at)
        SELECT
            gen_random_uuid(),
            a.id,
            btrim(t.tag),
            now() + (t.ord * INTERVAL '1 microsecond'),
            now() + (t.ord * INTERVAL '1 microsecond')
        FROM accounts a
        CROSS JOIN LATERAL unnest(a.interests) WITH ORDINALITY AS t(tag, ord)
        WHERE a.interests IS NOT NULL
          AND array_length(a.interests, 1) > 0
          AND btrim(t.tag) <> ''
        ORDER BY a.id, t.ord
        """
    )

    op.drop_column("accounts", "interests")


def downgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "interests",
            ARRAY(sa.String()),
            nullable=False,
            server_default="{}",
        ),
    )
    # Re-aggregate per-account rows back into the array, preserving the
    # insertion order via created_at.
    op.execute(
        """
        UPDATE accounts a
        SET interests = COALESCE(sub.tags, '{}')
        FROM (
            SELECT account_id, array_agg(text ORDER BY created_at) AS tags
            FROM interests
            GROUP BY account_id
        ) sub
        WHERE a.id = sub.account_id
        """
    )
    op.drop_index("ix_interests_account_id", table_name="interests")
    op.drop_table("interests")
