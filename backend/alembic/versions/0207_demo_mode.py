"""demo mode - accounts.is_demo and auth_sessions.demo_parent_session_id

Revision ID: 0207
Revises: 0206
Create Date: 2026-11-14

Demo mode (follow-up plan Step 1): the owner shows the product to coaches and
companies by opening sample accounts, without a staging environment. Demo
data therefore lives in production, and these two columns are what fence it.

  * accounts.is_demo - the sample people. Set only by
    services/demo.py::reset_demo, never by a request. Every fence (no email,
    no analytics, no real counterpart in a coach link, no email change, a
    small daily model budget) keys on it. Their addresses are on a `.invalid`
    domain, which the API's email validation already refuses, so nobody can
    request a sign-in link for one.
  * auth_sessions.demo_parent_session_id - set on a session that was opened
    INTO a demo account from an admin session, pointing at that admin
    session. "Exit demo" returns to it. ON DELETE SET NULL: if the parent row
    is swept, exiting simply signs out.

NOT NULL with server default false, so every existing account reads as "not
demo" with no backfill. Forward-only in production; downgrade drops both
columns for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0207"
down_revision: str | None = "0206"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "auth_sessions",
        sa.Column(
            "demo_parent_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("auth_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("auth_sessions", "demo_parent_session_id")
    op.drop_column("accounts", "is_demo")
