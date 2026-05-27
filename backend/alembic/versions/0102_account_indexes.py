"""Account-scoped composite B-tree indexes (Bucket B B9)

Revision ID: 0102
Revises: 0101
Create Date: 2026-05-27

Closes the post-0033 index gap flagged in the May 26 UAT readiness
assessment (Lens 1 — Database). The 0033 tenancy collapse (single-account
model since Phase 1.8) consolidated `profile_id → account_id` across
child tables and silently dropped indexes along the way. Postgres does
NOT auto-index foreign keys, so columns that look indexed (because they
have an FK constraint) actually fall back to seq-scan on
`WHERE account_id = ?` lookups.

Three composites added, each backed by a real query path verified by
grepping `backend/app/api/` before writing this migration:

1. `ix_jobs_account_created` on `jobs(account_id, created_at)`
   The primary jobs-list endpoint at `api/jobs.py` orders by created_at
   desc within account scope. `jobs.account_id` has NO index today;
   this composite covers both the list ordering AND single-column
   `WHERE account_id = ?` via leftmost-prefix. No `DESC` clause in the
   index definition — Postgres B-trees scan forward and backward equally
   well, and dropping the explicit direction keeps the DDL aligned with
   the model's `Index()` declaration (autogenerate consistency). The
   B9 postmortem ADR (2026-05-27) captured the rationale.

2. `ix_jobs_account_status` on `jobs(account_id, status)`
   `api/jobs.py:152` filters by `Job.status` alongside the implicit
   account scope. Without this, status-filtered list queries fall back
   to seq-scan on the (account_id-scanned) result.

3. `ix_coach_sessions_account_status_context` on
   `coach_sessions(account_id, status, context)`
   `api/coach.py:130-131` resolves the "current open coach session for
   this context" via a 3-column WHERE. `coach_sessions.account_id`
   already has a single-column index (declared on the column via
   `index=True`); this composite is the material upgrade for the
   resume-by-context path.

Three indexes were considered and dropped from the assessment's
list — already covered:

  - `master_cvs(account_id)` — covered by leftmost-prefix on
    `UniqueConstraint("account_id", "variant")` (uq_master_cv_variant)
  - `agent_refusals(account_id)` — covered by `index=True` on the column
    (creates `ix_agent_refusals_account_id`)
  - `llm_usage(account_id, created_at)` — already exists since
    migration 0011 (`ix_llm_usage_profile`, renamed semantics through
    the 0050 profile→account refactor)

Index creation uses `CREATE INDEX IF NOT EXISTS` so a partial-state
upgrade (e.g. one of the three already manually created in a hotfix)
is idempotent. Downgrade is symmetric `DROP INDEX IF EXISTS`. No
`CONCURRENTLY` — NAS Postgres is single-instance and the tables are
small enough that the brief AccessExclusiveLock during index build is
sub-second. Cloud-cutover will revisit this.
"""
from alembic import op

revision = "0102"
down_revision = "0101"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_jobs_account_created "
        "ON jobs (account_id, created_at)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_jobs_account_status "
        "ON jobs (account_id, status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_coach_sessions_account_status_context "
        "ON coach_sessions (account_id, status, context)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_coach_sessions_account_status_context")
    op.execute("DROP INDEX IF EXISTS ix_jobs_account_status")
    op.execute("DROP INDEX IF EXISTS ix_jobs_account_created")
