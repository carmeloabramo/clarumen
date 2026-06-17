"""access_requests table (segment lead capture for /for-coaches + /for-companies)

Revision ID: 0176
Revises: 0175
Create Date: 2026-06-17

Smoke-test for two new segment marketing pages (docs/13-decisions.md, 2026-06-17).
A visitor's "request access" submission is persisted here as the durable source
of truth; the endpoint also best-effort emails the founder. No FK to `accounts`
— the submitter is unauthenticated. CHECK pins `segment` to the two pages we
ship; widen it (don't drop it) if a third segment lands.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0176"
down_revision: str | None = "0175"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "access_requests",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("segment", sa.String(50), nullable=False),
        sa.Column("message", sa.Text, nullable=True),
        sa.Column("source_page", sa.String(80), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "segment IN ('coach', 'company')", name="ck_access_requests_segment"
        ),
    )
    op.create_index("ix_access_requests_email", "access_requests", ["email"])
    op.create_index(
        "ix_access_requests_created_at", "access_requests", ["created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_access_requests_created_at", table_name="access_requests")
    op.drop_index("ix_access_requests_email", table_name="access_requests")
    op.drop_table("access_requests")
