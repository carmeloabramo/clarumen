"""magic tokens - browser binding hash and pending invite code

Revision ID: 0208
Revises: 0207
Create Date: 2026-11-14

Low-severity security batch (follow-up plan Step 3, PR A4):

  * magic_tokens.browser_binding_hash - sha256 of a random value set as an
    HttpOnly cookie on the browser that asked for the link. /auth/verify
    signs in silently only when the same browser opens the link; any other
    browser is asked "continue as a***@x.com?" first. Stops someone from
    mailing you a link to THEIR account and having you work inside it
    without noticing (login CSRF). NULL for tokens issued before this
    migration - they get the confirmation step.
  * magic_tokens.invite_code_id - the invite code a new user gave at
    /auth/request. The code is now redeemed at /auth/verify (proof of
    mailbox), not at request, so requests with made-up addresses cannot
    use up someone's invite. ON DELETE SET NULL.

Both nullable, no backfill. Forward-only in production; downgrade drops both
columns for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0208"
down_revision: str | None = "0207"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "magic_tokens",
        sa.Column("browser_binding_hash", sa.String(64), nullable=True),
    )
    op.add_column(
        "magic_tokens",
        sa.Column(
            "invite_code_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invite_codes.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("magic_tokens", "invite_code_id")
    op.drop_column("magic_tokens", "browser_binding_hash")
