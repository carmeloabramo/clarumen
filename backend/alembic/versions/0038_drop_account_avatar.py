"""drop accounts.avatar (emoji/initials field removal)

Revision ID: 0038
Revises: 0037
Create Date: 2026-05-14

Avatars were an 8-char VARCHAR holding an emoji or initials — no
images, no upload. Clarumen is single-tenant per account, so the user
never sees another user's avatar, and admin views identify by
name + email. The field served no product purpose and added a
profile-imagery row to the personal-data inventory. See
docs/13-decisions.md (2026-05-14, avatar removal) for the rationale.

Forward-only. Downgrade re-adds the column with the prior default so
local dev round-trips work; the emoji values themselves are not
recoverable (acceptable — they were decorative and the user opted in
to the removal).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("accounts", "avatar")


def downgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column("avatar", sa.String(8), nullable=False, server_default=""),
    )
