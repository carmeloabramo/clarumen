"""auth_sessions table — server-side session records + revocation (Bucket B B4)

Revision ID: 0101
Revises: 0100
Create Date: 2026-05-27

Rebased from migration slot 0099 to 0101 at merge time — PR 5b
(`feat/bucket-a-prompts-5b`) shipped migrations 0099 + 0100 in parallel
to this branch, so this file claimed 0099 on its own branch but had to
be rebased after PR 5b merged to main. Substantive content unchanged
from the branch-local 0099 version; only the revision metadata moves.

Closes the "stateless cookie has no kill switch" gap from the May 26
security assessment (Lens 2). Today's ja_session cookie is a signed
itsdangerous blob carrying account_id directly. Consequences:

  - Revocation requires SESSION_SECRET rotation (forced logout for the
    entire user base — the only kill-switch).
  - No "logout everywhere" feature for a user worried about a leaked cookie.
  - No idle timeout (30-day max-age is the only expiry).
  - GDPR Art. 33 forensics weaker without a per-session activity record
    (the auth_events table from PR 4 / migration 0095 closes most of this
    but not the "which sessions were active when the breach happened"
    question).

This migration creates the auth_sessions table. The cookie payload
changes from {account_id} to {session_id} in a separate code ship that
swaps the itsdangerous salt to "account-session-v2" (forcing a one-time
re-authentication at cutover — acceptable in private beta with FF
traffic).

Schema:

  auth_sessions(
    id            uuid PRIMARY KEY,
    account_id    uuid FK accounts.id ON DELETE CASCADE,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz NOT NULL DEFAULT now(),
    revoked_at    timestamptz NULL,
    ua            text NULL,
    ip            inet NULL,
    CHECK (revoked_at IS NULL OR revoked_at >= created_at)
  )

Indexes:
  - (account_id, created_at DESC) — Settings panel "active sessions" list
  - (last_seen_at) — supports future idle-expiry sweep job

Naming: `auth_sessions` (not `sessions`) to (a) avoid the basename clash
between models/session.py (ORM module) and services/session.py (cookie
encode/decode), and (b) parallel the auth_events table from PR 4 — both
are part of the same audit/session/auth subsystem.

Downgrade drops the table and its indexes.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import INET, UUID

from alembic import op

revision: str = "0101"
down_revision: str | None = "0100"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "auth_sessions",
        sa.Column("id", UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ua", sa.Text(), nullable=True),
        sa.Column("ip", INET(), nullable=True),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_auth_sessions_revoked_after_created",
        ),
    )
    op.create_index(
        "ix_auth_sessions_account_created",
        "auth_sessions",
        ["account_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_auth_sessions_last_seen",
        "auth_sessions",
        ["last_seen_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_auth_sessions_last_seen", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_account_created", table_name="auth_sessions")
    op.drop_table("auth_sessions")
