"""one doc row per account; llm_usage (account_id, created_at) index

Revision ID: 0284
Revises: 0283
Create Date: 2026-12-05

Found by the Dec 5 2026 model-vs-schema drift cleanup:

- achievement_docs, career_base_docs, linkedin_docs and positioning_docs are
  one row per account (the models said `unique=True` and every reader uses
  `scalar_one_or_none()`), but no migration ever created the constraint. Two
  concurrent first writes could insert a second row, and every later read of
  that account would then 500 with MultipleResultsFound. This adds the
  UNIQUE constraint. If duplicates already exist the upgrade stops with a
  clear error instead of deleting anyone's data; resolve them by hand first.
- llm_usage had no index on account_id. The per-account budget check runs on
  every LLM call with `account_id = ? AND created_at >= ?`, and the
  spend-anomaly sweep uses the same filter.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0284"
down_revision: str | None = "0283"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DOC_TABLES = ("achievement_docs", "career_base_docs", "linkedin_docs", "positioning_docs")


def upgrade() -> None:
    conn = op.get_bind()
    dupes = {}
    for table in _DOC_TABLES:
        n = conn.execute(
            sa.text(
                f"SELECT count(*) FROM (SELECT account_id FROM {table} "
                "GROUP BY account_id HAVING count(*) > 1) d"
            )
        ).scalar_one()
        if n:
            dupes[table] = n
    if dupes:
        raise RuntimeError(
            f"0284: accounts with more than one row: {dupes}. Merge or delete the "
            "extra rows by hand, then re-run the migration."
        )
    for table in _DOC_TABLES:
        op.create_unique_constraint(f"{table}_account_id_key", table, ["account_id"])
    op.create_index("ix_llm_usage_account_created", "llm_usage", ["account_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_llm_usage_account_created", table_name="llm_usage")
    for table in reversed(_DOC_TABLES):
        op.drop_constraint(f"{table}_account_id_key", table, type_="unique")
