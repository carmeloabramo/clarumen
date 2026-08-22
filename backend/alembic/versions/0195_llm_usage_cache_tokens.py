"""llm_usage cache tokens — stop discarding the cached half of every prompt

Revision ID: 0195
Revises: 0194
Create Date: 2026-08-22

`_record_usage` captured only `msg.usage.input_tokens` and `output_tokens`.
In the Messages API those report the **uncached** portion of a request: when a
block carries `cache_control`, its tokens are reported separately as
`cache_creation_input_tokens` (billed 1.25x the input rate) and
`cache_read_input_tokens` (billed 0.1x). Nothing in this codebase read either
field, so both were silently dropped.

Eleven agent modules use `cache_control` — the shared `_strategy_context` block
(Career Base, master CVs, achievements, positioning, personality results) is
cached on every agent that needs context. That block is exactly the large,
repeated part of the prompt, which means the tokens being discarded are the
ones there are most of.

The visible symptom was implausibly small averages: ~3.4k input tokens per call
on an account whose prompts carry a full career history. `docs/14-pricing.md`
calls `llm_usage.cost_cents` "the authoritative source for what things actually
cost"; it could not be, while a whole billing category was missing.

Two columns rather than one, because the two are priced differently and only
separate counts allow the cost to be recomputed later. Tokens are the durable
record here — `cost_cents` is derived from them at write time and frozen, which
has already caused one problem: the 2026-06-21 rate correction (Opus was 3x too
high) never backfilled existing rows, so historical `cost_cents` is not
comparable across that date. Storing exact token counts means any future rate
correction is a recomputation instead of an archaeology exercise.

NOT NULL DEFAULT 0 so existing rows stay readable and SUM() keeps working. Zero
is honest for pre-migration rows: it records that the number is unknown, and
these rows already undercount for the same reason.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0195"
down_revision: str = "0194"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "llm_usage",
        sa.Column(
            "cache_creation_tokens",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "llm_usage",
        sa.Column(
            "cache_read_tokens",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("llm_usage", "cache_read_tokens")
    op.drop_column("llm_usage", "cache_creation_tokens")
