"""lower thinking_effort to 'low' on remaining synchronous agents

Revision ID: 0058
Revises: 0057
Create Date: 2026-05-17

Follow-on to 0057. The 504 mitigation generalises: every synchronous
generation endpoint behind the reverse proxy has the same risk if
its prompt-template `thinking_effort` is 'medium' and its output
ceiling is generous. Three remaining at-risk kinds get the same
treatment as `interview_prep`:

- `assessment`: paired with assessor.py dropping max_tokens 16000 → 8000.
  The JSON-output assessment comfortably fits in 8k; 16k was wildly
  overcautious and the retry path already used 8k.
- `cv_composer`: keeps max_tokens=6000 (already tight); just the effort
  drops.
- `cover_letter`: keeps max_tokens=4000 (already tight); just the effort
  drops.

Coach synthesis kinds (`coach_synthesis`, `coach_offer_decision_synthesis`,
`coach_promotion_synthesis`) deliberately stay at `high` — they run from
a session UI where the user expects a longer wait and the depth payoff
is largest.

`cv_splitter` stays at `low` (no change).

Forward-only in production per docs/12-cloud-migration-checklist.md.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0058"
down_revision: str | None = "0057"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_KINDS = ("assessment", "cv_composer", "cover_letter")


def upgrade() -> None:
    for kind in _KINDS:
        op.execute(
            sa.text(
                "UPDATE prompt_templates SET thinking_effort = :e WHERE kind = :k"
            ).bindparams(k=kind, e="low")
        )


def downgrade() -> None:
    for kind in _KINDS:
        op.execute(
            sa.text(
                "UPDATE prompt_templates SET thinking_effort = :e WHERE kind = :k"
            ).bindparams(k=kind, e="medium")
        )
