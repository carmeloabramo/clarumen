"""achievements.metric_dismissed_at — dismiss the needs-metric nudge

Revision ID: 0114
Revises: 0113
Create Date: 2026-05-29

Adds a nullable ``metric_dismissed_at TIMESTAMPTZ`` to ``achievements``.

Part of the CV-quantification closure (2026-05-29 ADR): achievements with a
NULL ``metric`` are surfaced in the UI as "missing a number" so the candidate
can fill the gap the extractor deliberately left (migration 0110). But some
achievements are genuinely qualitative (golden-rule 4 non-numeric fallback) and
should not be nudged forever — setting ``metric_dismissed_at`` marks such a row
"not applicable". ``AchievementOut.needs_metric`` is derived as
``metric is empty AND metric_dismissed_at IS NULL``.

NULL = never dismissed. No backfill: existing rows read NULL (so a null-metric
achievement starts off flagged, which is the intended behaviour).

Downgrade drops the column.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0114"
down_revision: str | None = "0113"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "achievements",
        sa.Column("metric_dismissed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("achievements", "metric_dismissed_at")
