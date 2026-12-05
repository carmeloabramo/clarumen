"""coach memory fold watermark: fold idle sessions, retry failed folds

Revision ID: 0224
Revises: 0223
Create Date: 2026-12-05

Why
---
Coach memory was only ever written from the two close endpoints. In practice
most sessions are never closed: `/coach/sessions/current` hands the same open
session back every visit, so a user who just leaves and comes back days later
never has anything remembered until they press "Start fresh". And a fold that
failed (LLM error, or still over budget after the consolidation retry) was
logged and dropped; the next close only folds its own session.

This adds a per-session watermark so a daily sweep (`app.cron` →
`coach_memory.fold_pending_sessions`) can fold sessions that are closed OR idle
for 24 hours, retry failed folds a bounded number of times, and fold only the
NEW turns of a session that was resumed after an earlier fold.

Columns (all on coach_sessions)
- memory_folded_msgs: len(messages) at the last successful fold. NULL = never
  folded. A session is due when it has more messages than this.
- memory_folded_synthesis: the last fold included the synthesis. A synthesis
  generated after an idle fold makes the session due again.
- memory_fold_failures: failed attempts. The sweep stops at 3.

Backfill
--------
1. Sessions already folded (their id is in either the entries-era or the legacy
   idempotency list on `coach_memory`) get a watermark at their current length,
   so the sweep never refolds them.
2. Sessions last active more than 30 days ago that were never folded are also
   watermarked, deliberately skipped. Folding months of old sessions out of
   order would push stale facts over newer memory, and is a cost spike on the
   first cron run for no user-visible gain.

Rollout
-------
Nullable / defaulted columns only, so old instances keep working during the
Render deploy window. A session an OLD instance folds in that window lands in
`entry_source_session_ids` without a watermark; `compact_coach_memory` treats
that as already folded and just sets the watermark, so it is never folded twice.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0224"
down_revision: str | None = "0223"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Exposed for the real-Postgres test, which drives it against seeded rows (CI's
# fresh database has nothing for it to match).
BACKFILL_FOLDED_SQL = """
UPDATE coach_sessions s
SET memory_folded_msgs = jsonb_array_length(s.messages),
    memory_folded_synthesis = (s.synthesis IS NOT NULL)
FROM coach_memory m
WHERE m.account_id = s.account_id
  AND m.context = s.context
  AND s.memory_folded_msgs IS NULL
  AND (
    m.entry_source_session_ids ? s.id::text
    OR m.source_session_ids ? s.id::text
  )
"""

BACKFILL_STALE_SQL = """
UPDATE coach_sessions s
SET memory_folded_msgs = jsonb_array_length(s.messages),
    memory_folded_synthesis = (s.synthesis IS NOT NULL)
WHERE s.memory_folded_msgs IS NULL
  AND s.updated_at < now() - interval '30 days'
"""


def upgrade() -> None:
    op.add_column(
        "coach_sessions",
        sa.Column("memory_folded_msgs", sa.Integer(), nullable=True),
    )
    op.add_column(
        "coach_sessions",
        sa.Column(
            "memory_folded_synthesis",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "coach_sessions",
        sa.Column(
            "memory_fold_failures",
            sa.SmallInteger(),
            nullable=False,
            server_default="0",
        ),
    )
    bind = op.get_bind()
    bind.execute(sa.text(BACKFILL_FOLDED_SQL))
    bind.execute(sa.text(BACKFILL_STALE_SQL))


def downgrade() -> None:
    op.drop_column("coach_sessions", "memory_fold_failures")
    op.drop_column("coach_sessions", "memory_folded_synthesis")
    op.drop_column("coach_sessions", "memory_folded_msgs")
