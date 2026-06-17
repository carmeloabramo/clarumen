"""invite_codes table + platform invites_required flag + accounts.invite_code_id

Revision ID: 0174
Revises: 0173
Create Date: 2026-06-17

Friends-and-family signup gate (docs/13-decisions.md, 2026-06-17). Account
creation at `/auth/request` was ungated — any email auto-provisioned an
account. This adds a server-enforced invite-code gate.

Design points:
- `invite_codes` stores only the SHA-256 `code_hash` (same hash-at-rest pattern
  as `magic_tokens`); the raw code is shown once at mint and never persisted.
- `max_uses` (default 1) covers both a single-use per-person code and a
  capped "family batch" code with one model. `uses` is bumped by an atomic
  `UPDATE ... WHERE uses < max_uses ... RETURNING` so concurrent redemptions
  can't over-spend a code. The CHECK keeps `0 <= uses <= max_uses` as an
  invariant.
- `platform_config.invites_required` (default FALSE) flips the gate on/off
  with no deploy — stays FALSE in dev/test so existing behaviour is unchanged.
- `accounts.invite_code_id` (SET NULL) records which code an account redeemed,
  for attribution; SET NULL so revoking/deleting a code never blocks account
  deletion or erasure.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0174"
down_revision: str | None = "0173"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "invite_codes",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("label", sa.Text, nullable=False),
        sa.Column("max_uses", sa.Integer, nullable=False, server_default="1"),
        sa.Column("uses", sa.Integer, nullable=False, server_default="0"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("max_uses >= 1", name="ck_invite_codes_max_uses"),
        sa.CheckConstraint(
            "uses >= 0 AND uses <= max_uses", name="ck_invite_codes_uses"
        ),
    )
    op.create_index(
        "ix_invite_codes_code_hash", "invite_codes", ["code_hash"], unique=True
    )

    op.add_column(
        "platform_config",
        sa.Column(
            "invites_required",
            sa.Boolean,
            nullable=False,
            server_default=sa.false(),
        ),
    )

    op.add_column(
        "accounts",
        sa.Column(
            "invite_code_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invite_codes.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("accounts", "invite_code_id")
    op.drop_column("platform_config", "invites_required")
    op.drop_index("ix_invite_codes_code_hash", table_name="invite_codes")
    op.drop_table("invite_codes")
