"""widen events.event + events.distinct_id to 255; add profile_id index

Revision ID: 0030
Revises: 0029
Create Date: 2026-05-13

Post-ship adjustments to migration 0029 caught by the code-reviewer postmortem:

- ``events.event`` and ``events.distinct_id`` are widened from VARCHAR(64) to
  VARCHAR(255). Matches PostHog's event-name column width; leaves room for a
  future namespaced taxonomy (e.g. ``"job.application.status_changed"``)
  without a second migration. distinct_id widening leaves room for cookie-id
  schemes longer than a bare UUID.
- ``ix_events_profile_created`` index on ``(profile_id, created_at)`` is
  added. Per-profile funnels (e.g. "how many coach messages did this profile
  send this week?") were the obvious gap in 0029's index set.

Forward-only in production per docs/12-cloud-migration-checklist.md. The
downgrade narrows back to VARCHAR(64) — only safe if no event names or
distinct_ids have been inserted that exceed that length.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "events",
        "event",
        existing_type=sa.String(64),
        type_=sa.String(255),
        existing_nullable=False,
    )
    op.alter_column(
        "events",
        "distinct_id",
        existing_type=sa.String(64),
        type_=sa.String(255),
        existing_nullable=True,
    )
    op.create_index(
        "ix_events_profile_created", "events", ["profile_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_events_profile_created", table_name="events")
    op.alter_column(
        "events",
        "distinct_id",
        existing_type=sa.String(255),
        type_=sa.String(64),
        existing_nullable=True,
    )
    op.alter_column(
        "events",
        "event",
        existing_type=sa.String(255),
        type_=sa.String(64),
        existing_nullable=False,
    )
