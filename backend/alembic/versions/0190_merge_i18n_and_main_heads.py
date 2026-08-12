"""merge the 0188 (main) and 0189 (i18n branch) alembic heads

Revision ID: 0190
Revises: 0188, 0189
Create Date: 2026-08-12

feat/assessment-test-i18n branched at 0186 and added 0189
(accounts.first_verified_at). main independently advanced 0186 -> 0187
(enrich_clean_v3_language) -> 0188 (revert_sonnet_5_prompt_pins). Merging main
into the branch leaves two alembic heads (0188 and 0189), both descending from
0186, so `alembic upgrade head` fails with "multiple heads present". This is a
no-op merge migration that unifies them into a single head — no schema change,
no data change."""
from collections.abc import Sequence

revision: str = "0190"
down_revision: tuple[str, str] = ("0188", "0189")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
