"""collapse profile to account — one user = one account

Revision ID: 0033
Revises: 0032
Create Date: 2026-05-14

Phase 1.8 — drops the Profile tenancy layer. One account = one user = one
career direction. See docs/13-decisions.md (2026-05-14, Phase 1.8 ADR) for
the rationale.

Destructive and forward-only. For any account with >1 profile, only the
most-recently-updated profile's data is preserved; all other profile data
is dropped. The downgrade explicitly raises NotImplementedError.

Operations:
1. Add the 6 Profile fields to accounts (name, avatar, is_admin,
   subscription_status, intent_answer, intent_path) as nullable, server-
   default-bearing columns.
2. Pick a primary profile per account: most-recently-updated profiles row,
   tiebreak by created_at DESC. Backfill account columns from that profile.
3. Drop every non-primary profile and its dependent rows (via cascade or
   explicit DELETE for tables whose profile_id FK is SET NULL rather than
   CASCADE).
4. For each profile-keyed table, add nullable account_id, backfill via
   JOIN, drop now-orphan rows, make account_id NOT NULL, drop profile_id
   and the old FK / unique constraints / indexes.
5. Drop the profiles table.
6. NOT NULL + tidy up account columns where appropriate.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Tables that carry profile_id today. Listed in dependency-safe order
# (children before parents is not actually required because we're not
# dropping FKs first, but the order matches the inventory in the plan).
_PROFILE_SCOPED_TABLES = [
    ("jobs", None),  # (table_name, unique_constraint_to_rebuild_or_None)
    ("master_cvs", ("uq_master_cv_variant", ("variant",))),
    ("achievement_docs", None),
    ("positioning_docs", None),
    ("linkedin_docs", None),
    ("career_base_docs", None),
    ("personality_results", ("uq_personality_result", ("test_kind",))),
    ("coach_sessions", None),
    ("career_roles", None),
    ("agent_refusals", None),
    ("llm_usage", None),
]


def upgrade() -> None:
    bind = op.get_bind()

    # ------------------------------------------------------------------
    # 1. Add the absorbed Profile fields to accounts.
    # ------------------------------------------------------------------
    op.add_column(
        "accounts",
        sa.Column("name", sa.String(120), nullable=False, server_default=""),
    )
    op.add_column(
        "accounts",
        sa.Column("avatar", sa.String(8), nullable=False, server_default=""),
    )
    op.add_column(
        "accounts",
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "accounts",
        sa.Column(
            "subscription_status",
            sa.String(20),
            nullable=False,
            server_default="active",
        ),
    )
    op.add_column(
        "accounts",
        sa.Column("intent_answer", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "accounts",
        sa.Column("intent_path", sa.String(16), nullable=False, server_default=""),
    )

    # ------------------------------------------------------------------
    # 2. For each account, pick the primary profile (latest updated_at,
    #    tiebreak by created_at DESC) and copy its fields onto the account.
    #    Accounts with zero profiles keep the column defaults.
    # ------------------------------------------------------------------
    bind.execute(
        sa.text(
            """
            WITH ranked AS (
                SELECT
                    p.id,
                    p.account_id,
                    p.name,
                    p.avatar,
                    p.is_admin,
                    p.subscription_status,
                    p.intent_answer,
                    p.intent_path,
                    ROW_NUMBER() OVER (
                        PARTITION BY p.account_id
                        ORDER BY p.updated_at DESC NULLS LAST, p.created_at DESC
                    ) AS rn
                FROM profiles p
                WHERE p.account_id IS NOT NULL
            )
            UPDATE accounts a
            SET
                name = r.name,
                avatar = COALESCE(r.avatar, ''),
                is_admin = r.is_admin,
                subscription_status = r.subscription_status,
                intent_answer = COALESCE(r.intent_answer, ''),
                intent_path = COALESCE(r.intent_path, '')
            FROM ranked r
            WHERE r.rn = 1 AND r.account_id = a.id
            """
        )
    )

    # ------------------------------------------------------------------
    # 3. Build a primary-profile-id set so we can prune non-primary rows.
    #    Stored in a temp table for the duration of the migration.
    # ------------------------------------------------------------------
    bind.execute(
        sa.text(
            """
            CREATE TEMP TABLE _primary_profiles ON COMMIT DROP AS
            SELECT id, account_id FROM (
                SELECT
                    p.id,
                    p.account_id,
                    ROW_NUMBER() OVER (
                        PARTITION BY p.account_id
                        ORDER BY p.updated_at DESC NULLS LAST, p.created_at DESC
                    ) AS rn
                FROM profiles p
                WHERE p.account_id IS NOT NULL
            ) ranked WHERE rn = 1
            """
        )
    )

    # ------------------------------------------------------------------
    # 4. For each profile-scoped table: drop non-primary rows, add
    #    account_id, backfill, drop orphans, NOT NULL it, drop profile_id.
    # ------------------------------------------------------------------
    for table_name, unique_to_rebuild in _PROFILE_SCOPED_TABLES:
        # 4a. Drop rows whose profile is not the primary for its account
        #     (and any orphaned-account rows along the way).
        bind.execute(
            sa.text(
                f"""
                DELETE FROM {table_name}
                WHERE profile_id NOT IN (SELECT id FROM _primary_profiles)
                """
            )
        )

        # 4b. Add account_id (nullable for now).
        op.add_column(
            table_name,
            sa.Column(
                "account_id",
                sa.dialects.postgresql.UUID(as_uuid=True),
                nullable=True,
            ),
        )

        # 4c. Backfill from the surviving profile rows.
        bind.execute(
            sa.text(
                f"""
                UPDATE {table_name} t
                SET account_id = pp.account_id
                FROM _primary_profiles pp
                WHERE t.profile_id = pp.id
                """
            )
        )

        # 4d. Anything left with NULL account_id at this point is data we
        #     can't tie to an account — drop it.
        bind.execute(
            sa.text(f"DELETE FROM {table_name} WHERE account_id IS NULL")
        )

        # 4e. NOT NULL + FK to accounts.
        op.alter_column(table_name, "account_id", nullable=False)
        op.create_foreign_key(
            f"fk_{table_name}_account_id",
            table_name,
            "accounts",
            ["account_id"],
            ["id"],
            ondelete="CASCADE",
        )

        # 4f. Rebuild any unique constraint that referenced profile_id.
        if unique_to_rebuild is not None:
            old_name, extra_cols = unique_to_rebuild
            op.drop_constraint(old_name, table_name, type_="unique")
            op.create_unique_constraint(
                old_name,
                table_name,
                ["account_id", *extra_cols],
            )

        # 4g. Drop the old profile_id column and any index it carried.
        #     The implicit FK constraint goes with the column drop.
        op.drop_column(table_name, "profile_id")

    # Special-case: feedback and events both carried profile_id alongside
    # account_id. Plan calls for dropping the profile_id column entirely
    # since these are account-level analytics.
    bind.execute(sa.text("ALTER TABLE feedback DROP COLUMN IF EXISTS profile_id"))
    bind.execute(sa.text("ALTER TABLE events DROP COLUMN IF EXISTS profile_id"))

    # Drop the ix_events_profile_created index if it survived (it referenced
    # profile_id which is now gone). The composite index is replaced by a
    # plain (account_id, created_at) — events already has that index from 0029.
    bind.execute(sa.text("DROP INDEX IF EXISTS ix_events_profile_created"))

    # Per-table indexes on (account_id, ...) for the formerly-profile-scoped
    # tables so list queries stay fast.
    op.create_index(
        "ix_career_roles_account_start",
        "career_roles",
        ["account_id", "start_date"],
    )
    # Drop the now-stale profile-based index if present.
    bind.execute(sa.text("DROP INDEX IF EXISTS ix_career_roles_profile_start"))

    # Rename platform_config.profile_daily_budget_cents → account_daily_budget_cents
    # to match the new tenancy naming. Config row content is preserved.
    op.alter_column(
        "platform_config",
        "profile_daily_budget_cents",
        new_column_name="account_daily_budget_cents",
    )

    # ------------------------------------------------------------------
    # 5. Drop the profiles table.
    # ------------------------------------------------------------------
    op.drop_table("profiles")


def downgrade() -> None:
    raise NotImplementedError(
        "Phase 1.8 collapse is destructive and forward-only. Restore from a "
        "pre-migration backup if you need the multi-profile model back."
    )
