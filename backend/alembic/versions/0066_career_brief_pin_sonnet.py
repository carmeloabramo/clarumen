"""pin career_brief_compose to Sonnet 4.6 (post-ship cost fix)

Revision ID: 0066
Revises: 0065
Create Date: 2026-05-19

Code-review follow-up on 0065. The seed INSERT in 0065 omitted the
`model` column, so the row landed with model=NULL. `_default_model()`
falls back to the LLM_MODEL env var (currently `claude-opus-4-7`),
which means the brief composes on Opus instead of the Sonnet
intended by the cost-routing table in CLAUDE.md. Per-compose cost
is 3-5x what was planned.

This migration UPDATEs the row to set `model='claude-sonnet-4-6'`.
Fresh systems where 0065 has not yet been applied will INSERT NULL
and then UPDATE to Sonnet; production systems where 0065 already
applied get the same end state via the UPDATE alone.

Idempotent: the WHERE clause matches model IS NULL so re-running
after a manual /admin/prompts edit (which may have set a different
model) is a no-op. Same defensive pattern as 0049's audit-row
ON CONFLICT DO NOTHING.

Forward-only. Downgrade resets the row to model=NULL.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0066"
down_revision: str | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE prompt_templates SET model = 'claude-sonnet-4-6' "
        "WHERE kind = 'career_brief_compose' AND model IS NULL"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE prompt_templates SET model = NULL "
        "WHERE kind = 'career_brief_compose' AND model = 'claude-sonnet-4-6'"
    )
