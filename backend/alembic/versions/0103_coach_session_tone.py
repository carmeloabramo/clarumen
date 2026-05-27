"""coach_sessions.tone — per-session tone control (Bucket B B25)

Revision ID: 0103
Revises: 0102
Create Date: 2026-05-27

Closes Bucket B item B25 from `docs/15-uat-readiness-assessment.md:299`:
"Adaptive directive/facilitative tone control (slider in coach UI)".

Adds a nullable `tone VARCHAR(40)` column to `coach_sessions` with a
CHECK constraint enumerating the three valid values. NULL is the
default and produces byte-identical prompt assembly to today (no extra
system block appended) — so existing sessions retain current behaviour
without a backfill.

Enum values:
  - 'facilitative' — lean heavier on OARS-O/R/A; trust the user to
    find their own answer; advice/information ≤1 per turn.
  - 'balanced'     — base prompt behaviour; mix questions, reflections,
    occasional suggestions when the user names a stuck point.
  - 'directive'    — concrete next-step pointers when the user asks;
    still preserves evidence-grounding and their-words discipline.

The tone modifier is read at `coach.send_message` time and threaded into
`coach_turn_stream`, where `_build_system` appends an uncached directive
block AFTER the cached strategy + memory blocks and AFTER the context
addendum, before the language directive. Cache discipline holds — the
new block does not invalidate the cached prefix.

Downgrade drops the column and its check constraint.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0103"
down_revision: str | None = "0102"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "coach_sessions",
        sa.Column("tone", sa.String(length=40), nullable=True),
    )
    op.create_check_constraint(
        "ck_coach_sessions_tone_enum",
        "coach_sessions",
        "tone IS NULL OR tone IN ('facilitative', 'balanced', 'directive')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_coach_sessions_tone_enum",
        "coach_sessions",
        type_="check",
    )
    op.drop_column("coach_sessions", "tone")
