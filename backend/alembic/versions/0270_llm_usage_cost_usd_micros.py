"""llm_usage.cost_usd_micros — the charge the provider reported

Revision ID: 0270
Revises: 0269
Create Date: 2026-12-06

OpenRouter (the planned replacement for Bedrock) returns the billed charge on
every response as `usage.cost`, in USD. Storing it exactly lets budgets and the
spend-anomaly check see real spend for any vendor; `agents/pricing.py` only
knows Claude list prices, would price a Mistral or OpenAI call at the Opus
fallback rate, and misses OpenRouter's EU uplift and credit fee.

Millionths of a USD in a BIGINT: exact for sub-cent calls (a classifier call
is ~$0.00005), no float rounding, and no money type. Nullable with no default:
NULL means "provider reported no charge" (direct API, Bedrock, and every row
written before this migration), which is different from a real 0.

Additive and metadata-only on Postgres 16 (nullable, no default), so no table
rewrite and no long lock on llm_usage.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0270"
down_revision: str | None = "0269"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # llm_usage takes an insert on every LLM call. Both statements need a brief
    # ACCESS EXCLUSIVE lock: fail fast rather than queue behind a long reader
    # and stall every call behind us.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column("llm_usage", sa.Column("cost_usd_micros", sa.BigInteger(), nullable=True))
    # NOT VALID skips the full-table scan under that lock. Nothing to validate:
    # the column is new and NULL on every existing row; new rows are checked.
    op.execute(
        "ALTER TABLE llm_usage ADD CONSTRAINT ck_llm_usage_cost_usd_micros_nonneg "
        "CHECK (cost_usd_micros IS NULL OR cost_usd_micros >= 0) NOT VALID"
    )


def downgrade() -> None:
    op.drop_constraint("ck_llm_usage_cost_usd_micros_nonneg", "llm_usage", type_="check")
    op.drop_column("llm_usage", "cost_usd_micros")
