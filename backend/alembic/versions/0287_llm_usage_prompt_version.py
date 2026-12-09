"""llm_usage.prompt_kind + prompt_version — which prompt each call ran

Revision ID: 0287
Revises: 0286
Create Date: 2026-12-09

Phase 1 of the eval-driven prompts plan (docs/13-decisions.md, 2026-12-09).
`llm_usage.agent` is a logging name that differs from the prompt kind for the
coach, assessor and synthesis paths, and no row said which prompt version ran.
So a change in cost, latency or failure rate could not be tied to a prompt
bump. Both columns are filled by `call()` / `call_stream()` when the caller
passes `prompt_kind`; NULL for bypass agents and every row written before
this migration.

Additive and metadata-only on Postgres 16 (nullable, no default): no table
rewrite, no long lock on llm_usage.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0287"
down_revision: str | None = "0286"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # llm_usage takes an insert on every LLM call: fail fast rather than queue
    # behind a long reader and stall every call behind us (same as 0270).
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column("llm_usage", sa.Column("prompt_kind", sa.String(40), nullable=True))
    op.add_column("llm_usage", sa.Column("prompt_version", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("llm_usage", "prompt_version")
    op.drop_column("llm_usage", "prompt_kind")
