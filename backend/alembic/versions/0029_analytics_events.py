"""add analytics events table

Revision ID: 0029
Revises: 0028
Create Date: 2026-05-13

In-house product analytics (Phase 1.5 final item). One row per discrete user
action, schema-mirrored to PostHog's event shape so a future migration to
PostHog Cloud (or any compatible service) is mechanical: rename columns to
the vendor's keys and stream the rows. See docs/13-decisions.md for the
PostHog-vs-in-house decision and the field-shape research.

- ``distinct_id`` (nullable until v1.1 anonymous tracking lands): unifies the
  same actor across the auth boundary. For now, set to ``str(account_id)``
  for authenticated events. Once anonymous landing tracking ships, a
  ``clarumen_did`` cookie populates this for anonymous events, and an
  ``identified`` event at signup links the cookie-id to the new account_id.
- ``account_id`` / ``profile_id``: nullable FKs. ON DELETE SET NULL (not
  CASCADE): GDPR Art. 17 deletion preserves aggregate event counts while
  anonymising the row.
- ``event``: snake_case PostHog-style name (signup_completed, job_created,
  coach_message_sent, ...).
- ``properties``: JSONB. Free-shape per event. Avoid duplicating PII —
  account_id is the join key, not a property.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("distinct_id", sa.String(64), nullable=True),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "profile_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("event", sa.String(64), nullable=False),
        sa.Column(
            "properties",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_events_account_created", "events", ["account_id", "created_at"]
    )
    op.create_index(
        "ix_events_distinct_created", "events", ["distinct_id", "created_at"]
    )
    op.create_index("ix_events_event_created", "events", ["event", "created_at"])
    op.create_index("ix_events_created_at", "events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_events_created_at", table_name="events")
    op.drop_index("ix_events_event_created", table_name="events")
    op.drop_index("ix_events_distinct_created", table_name="events")
    op.drop_index("ix_events_account_created", table_name="events")
    op.drop_table("events")
