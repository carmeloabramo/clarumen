"""rename cv templates — classic_executive/modern_minimalist → plex_ledger/slate_accent

Revision ID: 0169
Revises: 0168
Create Date: 2026-06-13

The two non-default template identities were redesigned from scratch
(executive_bold stays). Stored `jobs.cv_template_used` values for the old
keys are remapped to their successors so existing tailored jobs render
under a valid stylesheet instead of raising "Unknown template":
  classic_executive → plex_ledger
  modern_minimalist → slate_accent
Historical JobEvent payloads keep the old names (display-only audit trail,
not remapped). Forward-only in prod; downgrade reverses for local dev.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0169'
down_revision: str | None = '0168'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FORWARD = {
    "classic_executive": "plex_ledger",
    "modern_minimalist": "slate_accent",
}


def upgrade() -> None:
    bind = op.get_bind()
    for old, new in _FORWARD.items():
        bind.execute(
            sa.text("UPDATE jobs SET cv_template_used = :new WHERE cv_template_used = :old"),
            {"new": new, "old": old},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for old, new in _FORWARD.items():
        bind.execute(
            sa.text("UPDATE jobs SET cv_template_used = :old WHERE cv_template_used = :new"),
            {"new": new, "old": old},
        )
