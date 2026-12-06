"""model_lab_batches.lanes / class_overrides — "compare makers" batches

Revision ID: 0271
Revises: 0270
Create Date: 2026-12-06

A makers batch compares up to 5 lanes (Anthropic, Mistral, ...), each a
{label, small, medium, large} set of OpenRouter ids; every case runs on the
lane's model for the case's size class (services/model_classes.py).
`class_overrides` ({kind: class}) moves a prompt kind to another class for
that batch only. Both NULL on model batches (and every older row).

Additive, nullable, no default: metadata-only on Postgres 16. The table is a
small admin-only log, so no lock_timeout dance is needed.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "0271"
down_revision: str | None = "0270"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("model_lab_batches", sa.Column("lanes", JSONB(), nullable=True))
    op.add_column("model_lab_batches", sa.Column("class_overrides", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("model_lab_batches", "class_overrides")
    op.drop_column("model_lab_batches", "lanes")
