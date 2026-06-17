"""index accounts.invite_code_id

Revision ID: 0175
Revises: 0174
Create Date: 2026-06-17

Forward-only follow-up to 0174 (the invite gate): index the referencing side of
the `accounts.invite_code_id` FK. Without it, "which accounts redeemed code X"
(attribution / revocation audit) and FK-validation scans seq-scan `accounts`.
Invisible at friends-and-family scale; correct to have before traffic grows.
Split out as its own revision because 0174 was already pushed/applied in CI —
migrations are forward-only, never edited in place.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0175"
down_revision: str | None = "0174"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_accounts_invite_code_id", "accounts", ["invite_code_id"])


def downgrade() -> None:
    op.drop_index("ix_accounts_invite_code_id", table_name="accounts")
