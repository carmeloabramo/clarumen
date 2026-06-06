"""drop career_roles.achievements JSONB (Phase 1.7 Phase E slice 5)

Revision ID: 0037
Revises: 0036
Create Date: 2026-05-14

Phase A built `career_roles.achievements` (a JSONB column carrying
inline {text, metric, skills} dicts) as a stop-gap before Phase C
introduced the structured Achievement table. Phase C and Phase E's
slice 1 plan deferred this drop to the same commit that rewires
RoleEditModal — that's slice 5, this migration.

If any role still carries non-empty inline achievements (founder DB
had 10 rows from the Phase A extract), backfill them into the
structured `achievements` table — keyed by role_id, copying skills
verbatim — before dropping the column. `text` ≤ 300 chars goes into
`title`; longer items put the truncated text in `title` and the full
text in `context` so nothing is lost.

Forward-only. Downgrade recreates the column with the prior default;
the JSONB data lost on the upgrade drop is not recoverable (backfilled
rows remain in the achievements table, which is the new source of
truth).
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            """
            INSERT INTO achievements
                (id, account_id, role_id, title, context, metric, skills, created_at, updated_at)
            SELECT
                gen_random_uuid(),
                cr.account_id,
                cr.id,
                LEFT(COALESCE(NULLIF(elem->>'text', ''), 'Untitled achievement'), 300),
                CASE WHEN length(elem->>'text') > 300 THEN elem->>'text' ELSE NULL END,
                NULLIF(elem->>'metric', ''),
                COALESCE(
                    ARRAY(SELECT jsonb_array_elements_text(elem->'skills')),
                    '{}'::text[]
                ),
                now(),
                now()
            FROM career_roles cr,
                 LATERAL jsonb_array_elements(cr.achievements) AS elem
            WHERE cr.achievements <> '[]'::jsonb
            """
        )
    )
    op.drop_column("career_roles", "achievements")


def downgrade() -> None:
    op.add_column(
        "career_roles",
        sa.Column(
            "achievements",
            sa.dialects.postgresql.JSONB(),
            nullable=False,
            server_default="[]",
        ),
    )
