"""job assessment lifecycle: status / timestamps / error capture for auto-fire

Revision ID: 0060
Revises: 0059
Create Date: 2026-05-17

Pairs with the application-layer change that auto-fires the assessment
when a job is saved (POST /jobs), removing the user-facing 60s+ wait
on the synchronous /jobs/{id}/assess call.

The lifecycle moves from binary (assessment_md empty/non-empty) to a
four-state machine:

  pending   — queued; background task will pick it up
  running   — LLM call in flight
  succeeded — assessment_md / assessment_json / fit_score / tier set
  failed    — last run failed; assessment_error carries the user-facing
              reason; user can Retry from the UI

Columns added to `jobs`:
  - assessment_status (NOT NULL, default 'pending')
  - assessment_at      — set on success; mirrors master_cvs.composed_at
  - assessment_started_at — set on transition to 'running'; used by the
                            orphan-sweep on app startup to re-queue
                            assessments stuck in 'running' (process death).
  - assessment_error   — user-facing reason on last failure; cleared on
                         success.

Backfill: existing rows with non-empty assessment_md get status
'succeeded' + assessment_at populated from updated_at (approximation;
real `assessed_at` wasn't tracked before this migration). Rows with
empty assessment_md get the default 'pending' — they'll auto-fire next
time the user opens them (the application layer's refresh button does
the same thing, so this is the same code path).

A partial index supports the two read patterns: concurrency-cap check
("how many running for this account right now?") and orphan-sweep
("what's been running too long?"). Both queries filter on
`assessment_status IN ('pending', 'running')` — the long tail of
succeeded rows stays out of the index.

Staleness detection is deliberately not in this migration. The user
chose "always-visible Refresh button" over "smart staleness banner"
for v1, so the `strategy_context_version` counter + bump-on-write
infrastructure stays off the schema. Adding it later is purely
additive.

Forward-only in production per docs/12-cloud-migration-checklist.md.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0060"
down_revision: str | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column(
            "assessment_status",
            sa.String(16),
            nullable=False,
            server_default="pending",
        ),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "assessment_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "assessment_started_at",
            sa.TIMESTAMP(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "assessment_error",
            sa.Text(),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        "jobs_assessment_status_check",
        "jobs",
        "assessment_status IN ('pending','running','succeeded','failed')",
    )
    # Backfill existing rows: assessments that completed pre-migration are
    # marked succeeded with assessment_at approximated from updated_at.
    op.execute(
        sa.text(
            "UPDATE jobs SET assessment_status = 'succeeded', "
            "assessment_at = updated_at WHERE assessment_md <> ''"
        )
    )
    # Partial index supports (a) concurrency-cap query per account and
    # (b) orphan-sweep query. The long tail of succeeded rows stays out
    # of the index — typical jobs table has 95%+ in terminal state.
    op.create_index(
        "ix_jobs_assessment_inflight",
        "jobs",
        ["account_id", "assessment_status"],
        postgresql_where=sa.text(
            "assessment_status IN ('pending', 'running')"
        ),
    )


def downgrade() -> None:
    op.drop_index("ix_jobs_assessment_inflight", table_name="jobs")
    op.drop_constraint("jobs_assessment_status_check", "jobs", type_="check")
    op.drop_column("jobs", "assessment_error")
    op.drop_column("jobs", "assessment_started_at")
    op.drop_column("jobs", "assessment_at")
    op.drop_column("jobs", "assessment_status")
