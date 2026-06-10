"""api_write_flags: ON DELETE SET NULL + account_ref so erasure can commit

Revision ID: 0158
Revises: 0157
Create Date: 2026-06-10

Improvement report P0-1 (docs/14-improvement-report.md). 0056 made
`account_id` ON DELETE RESTRICT for audit retention, but both account
delete paths (`accounts.py::delete_account`, `admin.py::delete_account`)
issue a bare `db.delete(account)` — any account with a flag row gets an
IntegrityError → 500, and GDPR Art. 17 erasure fails for exactly the
accounts most likely to have been flagged.

Fix at the schema layer rather than a per-call-site detach helper, so
the invariant holds for every current and future delete path:

  - `account_ref` (plain UUID, no FK) carries the flag's account
    identifier permanently. Populated at INSERT time by the injection
    filter and backfilled here for existing rows; NOT NULL after
    backfill, so the audit trail can never be empty.
  - The `account_id` FK becomes ON DELETE SET NULL and nullable.
    Account deletion now nulls the live link while `account_ref`
    preserves the identifier for investigations.

A detached flag row (`account_id IS NULL`) means "account erased after
this flag was written". The moderation endpoints outer-join accounts
and fall back to `account_ref`.

Forward-only in production per docs/12-cloud-migration-checklist.md.
The downgrade is destructive on detached rows: flags whose account was
erased cannot be re-attached under RESTRICT + NOT NULL, so they are
DELETEd (count not logged). Local-dev round-trips only — never run
against production data expecting reversibility.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

from alembic import op

revision: str = "0158"
down_revision: str | None = "0157"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "api_write_flags",
        sa.Column("account_ref", PG_UUID(as_uuid=True), nullable=True),
    )
    op.execute("UPDATE api_write_flags SET account_ref = account_id")
    op.alter_column("api_write_flags", "account_ref", nullable=False)

    op.drop_constraint(
        "api_write_flags_account_id_fkey", "api_write_flags", type_="foreignkey"
    )
    op.create_foreign_key(
        "api_write_flags_account_id_fkey",
        "api_write_flags",
        "accounts",
        ["account_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.alter_column("api_write_flags", "account_id", nullable=True)


def downgrade() -> None:
    # Detached rows reference erased accounts and cannot satisfy
    # RESTRICT + NOT NULL — drop them (destructive; see module docstring).
    op.execute("DELETE FROM api_write_flags WHERE account_id IS NULL")

    op.alter_column("api_write_flags", "account_id", nullable=False)
    op.drop_constraint(
        "api_write_flags_account_id_fkey", "api_write_flags", type_="foreignkey"
    )
    op.create_foreign_key(
        "api_write_flags_account_id_fkey",
        "api_write_flags",
        "accounts",
        ["account_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_column("api_write_flags", "account_ref")
