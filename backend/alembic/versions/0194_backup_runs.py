"""backup_runs — record each off-platform backup attempt so /admin/health can report outcome

Revision ID: 0194
Revises: 0193
Create Date: 2026-08-22

`/admin/health` originally reported `backup_configured`, read from
`settings.backup_*`. That was structurally broken: the backup credentials live
on `clarumen-cron` ONLY (deliberately — a backup the app's own credentials can
delete is not a backup), and `/admin/health` is served by `clarumen-api`. The
API can never see those variables, so the row read "NOT SET" permanently no
matter how correct the setup was — the same permanently-red-alarm defect that
`api_key_configured` had after the Bedrock cutover.

The fix is not to widen the credentials but to report the right thing.
Configuration is per-process; **outcome is shared state**. A row written by the
cron and read by the API crosses the process boundary that env vars cannot, and
it answers the better question: not "is this configured" but "when did a backup
last actually succeed".

That distinction matters because config can never detect the failure that
matters most — a backup that was configured correctly and then silently stopped
running. Config says "yes" right up until the restore fails.

Deliberately tiny and append-only: one row per attempt, failures included, so
the age of the last SUCCESS is computable independently of how many attempts
have happened since. The daily cron writes ~365 rows/year.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0194"
down_revision: str = "0193"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "backup_runs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, primary_key=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ok", sa.Boolean(), nullable=False),
        # The R2 object key on success. Nullable because a failed run has none —
        # and keeping failures in the same table is the point: "last attempt
        # failed" and "no attempt in three days" are different incidents.
        sa.Column("object_key", sa.Text(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        # Truncated at the call site. No credentials reach here: the message is
        # our own BackupError text, which carries subprocess stderr, and the
        # passphrase is passed via env rather than argv precisely so it cannot
        # appear in one.
        sa.Column("error", sa.Text(), nullable=True),
    )
    # The only query this table serves: "when did a backup last succeed?".
    # Partial index on ok=true so the lookup stays a single index hit as failed
    # attempts accumulate.
    op.create_index(
        "ix_backup_runs_ok_started",
        "backup_runs",
        ["started_at"],
        unique=False,
        postgresql_where=sa.text("ok"),
    )


def downgrade() -> None:
    op.drop_index("ix_backup_runs_ok_started", table_name="backup_runs")
    op.drop_table("backup_runs")
