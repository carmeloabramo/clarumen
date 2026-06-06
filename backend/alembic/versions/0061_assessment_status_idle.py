"""distinguish 'never-run' from 'queued': add 'idle' assessment_status

Revision ID: 0061
Revises: 0060
Create Date: 2026-05-17

Migration 0060's backfill conflated two states under `pending`:
  (a) new rows where the auto-fire BackgroundTask is queued/running
  (b) pre-existing rows where the user never clicked "Run assessment"
      and therefore no BackgroundTask was ever queued

The frontend polls anything in `pending`/`running` indefinitely. So
pre-existing un-assessed rows showed an eternal spinner with nothing
actually running in the background. User-visible symptom: clicking
into a job created before commit 4da0225 (auto-fire ship) showed a
"Queued" spinner that never resolved.

This migration adds an explicit `idle` sentinel for the
"never-assessed, no auto-fire queued" state. New rows from POST /jobs
continue to land at `pending` (the default) so the auto-fire flow is
unchanged. Pre-existing empty rows get backfilled to `idle` and the
frontend renders the original manual "Run assessment" button for them.

The 5-state enum is now:
  idle      — never been assessed; no auto-fire queued. UI shows Run.
  pending   — auto-fire queued; will start within seconds.
  running   — LLM call in flight.
  succeeded — assessment_md / assessment_json populated.
  failed    — last run failed; assessment_error has the reason.

ORDERING NOTE: the CHECK constraint must be widened to allow 'idle'
BEFORE the backfill UPDATE writes that value, otherwise Postgres
rejects the UPDATE with CheckViolation. The first version of this
migration had the order reversed and failed in production on the
first deploy (see lifecycle log 2026-05-17 14:38:29). This corrected
version drops + recreates the CHECK first.

Forward-only in production per docs/12-cloud-migration-checklist.md.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0061"
down_revision: str | None = "0060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Widen the CHECK constraint FIRST so step 2's UPDATE doesn't
    #    trip the old constraint. PG's ALTER CONSTRAINT doesn't support
    #    changing CHECK predicates in place — drop and re-create.
    op.drop_constraint("jobs_assessment_status_check", "jobs", type_="check")
    op.create_check_constraint(
        "jobs_assessment_status_check",
        "jobs",
        "assessment_status IN ('idle','pending','running','succeeded','failed')",
    )

    # 2. Backfill empty pre-existing rows from 'pending' to 'idle'.
    #    Predicate: status is the default 'pending' AND no auto-fire
    #    has been queued (assessment_started_at IS NULL) AND no result
    #    was ever written (assessment_md=''). This excludes any row
    #    whose BackgroundTask is currently legitimately queued.
    op.execute(
        sa.text(
            "UPDATE jobs SET assessment_status = 'idle' "
            "WHERE assessment_status = 'pending' "
            "AND assessment_started_at IS NULL "
            "AND assessment_md = ''"
        )
    )


def downgrade() -> None:
    # Reverse order: collapse 'idle' back into 'pending' FIRST so the
    # subsequent narrower CHECK constraint doesn't trip on existing
    # 'idle' rows.
    op.execute(
        sa.text(
            "UPDATE jobs SET assessment_status = 'pending' "
            "WHERE assessment_status = 'idle'"
        )
    )
    op.drop_constraint("jobs_assessment_status_check", "jobs", type_="check")
    op.create_check_constraint(
        "jobs_assessment_status_check",
        "jobs",
        "assessment_status IN ('pending','running','succeeded','failed')",
    )
