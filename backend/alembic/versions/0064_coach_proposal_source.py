"""add coach_extraction_proposals.source discriminator + user_saved idempotency index

Revision ID: 0064
Revises: 0063
Create Date: 2026-05-19

Code-review follow-up on the 2026-05-18 "visible coach scaffolding"
ship (commit TBD). Two blockers from the review:

(B1) `POST /coach/sessions/{id}/messages/{idx}/save-insight` was not
idempotent — a double-click or frontend retry created duplicate
pending proposals for the same message.

(B2) `POST /coach/sessions/{id}/extract` bulk-DELETEs every pending
proposal for a session before writing fresh extractor output. Before
the save-insight ship, every pending proposal was extractor-origin so
the wipe-and-replace was always correct; after the save-insight ship,
the sweep silently destroyed user-saved insights too.

This migration adds a `source` discriminator distinguishing
extractor-generated from user-saved proposals, and a partial UNIQUE
index on user-saved insights so the save-insight endpoint can be
made idempotent without a pre-INSERT lookup race.

Schema changes:
  - `source VARCHAR(20) NOT NULL DEFAULT 'extractor'` — discriminator.
    The DEFAULT means existing rows backfill to 'extractor' atomically
    with the ADD COLUMN; no separate backfill statement needed.
  - CHECK `source IN ('extractor', 'user_saved')`.
  - Partial UNIQUE INDEX on `(coach_session_id, source_message_index,
    target_table) WHERE status='pending' AND source='user_saved'` —
    prevents the same user turn being saved twice as a pending
    insight. Extractor proposals are exempt (they can legitimately
    produce multiple proposals per message: e.g. two achievements
    extracted from the same long user turn).

Companion code change (same commit):
  - `save_insight` writes `source='user_saved'`; on IntegrityError
    from the partial unique index, returns the existing pending row.
  - `extract_proposals` sweep adds `AND source='extractor'` to its
    DELETE predicate — user-saved insights survive re-extraction.

Forward-only nullable additions; downgrade drops the index, constraint,
and column in reverse order.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0064"
down_revision: str | None = "0063"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "coach_extraction_proposals",
        sa.Column(
            "source",
            sa.String(length=20),
            nullable=False,
            server_default="extractor",
        ),
    )
    op.create_check_constraint(
        "coach_extraction_proposals_source_check",
        "coach_extraction_proposals",
        "source IN ('extractor', 'user_saved')",
    )
    # Partial unique index — only enforces uniqueness on pending
    # user-saved insights. Extractor proposals (the same source_message_index
    # producing multiple per-turn outputs is legitimate for long turns)
    # are intentionally exempt. NULL source_message_index rows are also
    # exempt (NULLs are not equal in a unique-index sense and the
    # `IS NOT NULL` predicate makes that explicit for the planner).
    op.execute(
        "CREATE UNIQUE INDEX uq_coach_extraction_user_saved_pending "
        "ON coach_extraction_proposals "
        "(coach_session_id, source_message_index, target_table) "
        "WHERE status = 'pending' AND source = 'user_saved' "
        "AND source_message_index IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_coach_extraction_user_saved_pending")
    op.drop_constraint(
        "coach_extraction_proposals_source_check",
        "coach_extraction_proposals",
        type_="check",
    )
    op.drop_column("coach_extraction_proposals", "source")
