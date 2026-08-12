"""add accounts.first_verified_at - signup-vs-login classification

Revision ID: 0189
Revises: 0186
Create Date: 2026-08-12

Numbered 0189 (not 0187) to avoid colliding with main's 0187/0188, which this
branch (feat/assessment-test-i18n) predates. It chains from the branch head
0186; the 0186 fork with main's chain is reconciled (alembic merge) when the
i18n branch merges to main.

Fixes the is_new_account misclassification: verify_magic_link previously keyed
"is this a signup?" on account AGE (created within the 15-min token TTL), so a
user who signed up, logged out, and logged back in within 15 minutes was misread
as a new signup — routed back to /onboarding, emitting a spurious
signup_completed, and suppressing the new-device login notice.

New nullable column accounts.first_verified_at:
  - NULL       - the account has never completed a verify (its next verify is
                 the signup)
  - timestamp  - set once, on the first successful verify

Backfill: every EXISTING account is stamped with created_at so already-onboarded
users are NOT re-classified as signups on their next login. (This also stamps
any never-verified abandoned signups; harmless pre-launch — their eventual first
login just skips onboarding.) New accounts created after this migration default
to NULL and are correctly classified on their first verify.

Forward-only in production; downgrade drops the column for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0189"
down_revision: str | None = "0186"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column("first_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Backfill existing accounts so a returning user isn't misread as a signup.
    op.execute("UPDATE accounts SET first_verified_at = created_at")


def downgrade() -> None:
    op.drop_column("accounts", "first_verified_at")
