"""add coach_sessions.title for the visible-scaffolding ship

Revision ID: 0062
Revises: 0061
Create Date: 2026-05-18

Part of the P1 "make the coach scaffolding visible" ship. Adds a
nullable `title` column on `coach_sessions` so the chat header can
show a meaningful handle (seeded from focus_notes[:60] at session
creation, editable from the UI) instead of "Untitled session".

Forward-only nullable column — no backfill needed. Pre-existing rows
render the i18n "Untitled session" fallback until the user renames
them. Downgrade drops the column.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0062"
down_revision: str | None = "0061"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "coach_sessions",
        sa.Column("title", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("coach_sessions", "title")
