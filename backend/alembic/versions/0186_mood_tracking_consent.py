"""add accounts.mood_tracking_consent_at - GDPR Art. 9(2)(a) explicit consent

Revision ID: 0186
Revises: 0185
Create Date: 2026-08-01

Closes the gap flagged as risk 2 in docs/18-dpia-draft.md: mood logging is
plausibly GDPR Article 9 special-category data (health/wellbeing-adjacent),
and was riding on the general Art. 6(1)(b) contract-performance basis used
for career data generally, which isn't sufficient on its own for Art. 9
processing. This adds a distinct, explicit consent record.

New nullable column accounts.mood_tracking_consent_at:
  - NULL       - not consented (default), or previously withdrawn
  - timestamp  - consent granted at this time

Written by POST /accounts/me/mood-consent, cleared by DELETE (same
endpoint) — both emit an auth_events row (event_type
mood_consent_granted/mood_consent_revoked) so the consent history survives
a later withdrawal; the column itself only holds current state.
POST /accounts/me/mood is gated on this being non-NULL.

No backfill: existing accounts read as NULL (not consented) — the correct
conservative default. Any account that has already logged mood entries
before this migration keeps that historical data (retention question is
separate, tracked in docs/18) but must grant consent before logging again.

Forward-only in production; downgrade drops the column for local dev."""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0186"
down_revision: str | None = "0185"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column("mood_tracking_consent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("accounts", "mood_tracking_consent_at")
