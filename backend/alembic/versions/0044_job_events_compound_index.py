"""compound index on job_events for the home-summary interview-win query

Revision ID: 0044
Revises: 0043
Create Date: 2026-05-15

Commit `181a846` introduced a query on `job_events` filtering on
`(job_id via Job.account_id join, event_type, created_at)` for the
"Wins this week" interview surface on /home. The query runs on every
home-summary request. job_events is the fastest-growing table in the
schema (every status drag, every save) — without a compound index the
query degrades proportionally to total events per account, not the
7-day window.

Adds `(job_id, event_type, created_at)`. Postgres scans b-tree indexes
in either direction equally well, so this single index covers both the
home-summary's `order_by(created_at.asc())` use and any future
recent-events-first query without needing a second index with explicit
DESC ordering.

The `payload_json->>'to'` filter intentionally stays unindexed — once
`event_type='status_change'` has narrowed the set, the JSON expression
filter is cheap to apply per row and the maintenance cost of a JSONB
expression index outweighs the benefit at expected cardinalities.

Forward-only. Downgrade drops the index.
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_job_events_job_type_created",
        "job_events",
        ["job_id", "event_type", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_job_events_job_type_created", table_name="job_events")
