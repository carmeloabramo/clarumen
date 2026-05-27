"""enable pg_stat_statements extension (Bucket A item A16)

Revision ID: 0094
Revises: 0093
Create Date: 2026-05-27

Pre-UAT readiness ship (`docs/15-uat-readiness-assessment.md` Bucket A item A16).

Enables Postgres `pg_stat_statements` so query-level latency / call-count /
slow-query data is available during UAT. Without this, performance
investigation on the NAS is "guess and EXPLAIN"; with it, the data lands
free.

**Operator prerequisite (one-time, BEFORE running this migration):**

The extension requires `shared_preload_libraries='pg_stat_statements'` in
`postgresql.conf`. This is a Postgres restart, not an ALTER, so the operator
must:

  1. Edit `postgresql.conf` and add (or extend) the line:
        shared_preload_libraries = 'pg_stat_statements'
  2. Restart the Postgres container.
  3. Then run `alembic upgrade head` (this migration loads the extension).

If the operator skips step 1, this migration will succeed but the extension
will be inert — `pg_stat_statements` views will return zero rows. Running
the migration before the restart is safe (idempotent CREATE EXTENSION IF
NOT EXISTS) but the data won't accumulate until the restart happens.

See `docs/07-deployment.md` section "Observability — pg_stat_statements".

Downgrade drops the extension. The view data is discarded but the
`postgresql.conf` line stays in place (operator manages it).
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0094"
down_revision: str | None = "0093"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")


def downgrade() -> None:
    op.execute("DROP EXTENSION IF EXISTS pg_stat_statements")
