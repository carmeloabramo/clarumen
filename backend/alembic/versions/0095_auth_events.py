"""add auth_events audit table (Bucket A item A5)

Revision ID: 0095
Revises: 0094
Create Date: 2026-05-27

Pre-UAT readiness ship (`docs/15-uat-readiness-assessment.md` Bucket A A5).

Adds the auth_events append-only audit log. GDPR Art. 33 forensics
primitive: when answering "what did the attacker access during the breach
window?", this is the table that produces the per-account timeline.

Schema:

  auth_events(
    id          uuid PRIMARY KEY,
    account_id  uuid FK accounts.id ON DELETE SET NULL,
    event_type  text NOT NULL,
    ip          inet,
    ua          text,
    request_id  text,
    meta        jsonb,
    created_at  timestamptz NOT NULL DEFAULT now()
  )

Indexes:
  - (account_id, created_at) — per-account timeline lookup
  - (event_type, created_at) — count failures over a window for anomaly alerts

ON DELETE SET NULL on account_id preserves the audit trail after Art. 17
erasure in anonymised form. Retention policy is 90 days post-launch
(scheduled cleanup task — not in this migration).

Event types emitted today (auth.py wiring): magic_link_requested,
verify_success, verify_failure, logout. Future event types planned (not
in scope for this migration): key_decrypt (once crypto has callers),
admin_action.

Downgrade drops the table and its indexes.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID

from alembic import op

revision: str = "0095"
down_revision: str | None = "0094"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "auth_events",
        sa.Column("id", UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", UUID(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("ip", INET(), nullable=True),
        sa.Column("ua", sa.String(512), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("meta", JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_auth_events_account_created",
        "auth_events",
        ["account_id", "created_at"],
    )
    op.create_index(
        "ix_auth_events_event_created",
        "auth_events",
        ["event_type", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_auth_events_event_created", table_name="auth_events")
    op.drop_index("ix_auth_events_account_created", table_name="auth_events")
    op.drop_table("auth_events")
