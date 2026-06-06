"""split account language preferences — interface_language + cv_language

Revision ID: 0028
Revises: 0027
Create Date: 2026-05-13

Refines the language model shipped in 0026. The single ``preferred_language``
column conflated two distinct user choices: the UI + coaching language
(typically the user's mother tongue) and the language of generated artefacts
like tailored CVs and cover letters (often English as a business default,
regardless of mother tongue).

- ``accounts.preferred_language`` is renamed to ``accounts.interface_language``.
  Same semantics it had before: UI, magic-link emails, coach, assessor,
  interview prep, and CV splitter all respond in this language.

- ``accounts.cv_language`` is added (VARCHAR(5) NOT NULL DEFAULT 'en'). Drives
  the default language for tailored CVs and cover letters. The per-job
  confirmation modal in Phase B can override this at generation time via the
  ``target_language`` parameter on the tailor / cover-letter endpoints. The
  master CV is never translated.

``jobs.detected_language`` is preserved unchanged. It no longer drives any
agent output directly; the frontend uses it to trigger the per-job
confirmation prompt when it differs from the account's ``cv_language``.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "accounts",
        "preferred_language",
        new_column_name="interface_language",
        existing_type=sa.String(length=5),
        existing_nullable=False,
        existing_server_default="en",
    )
    op.add_column(
        "accounts",
        sa.Column(
            "cv_language",
            sa.String(length=5),
            nullable=False,
            server_default="en",
        ),
    )


def downgrade() -> None:
    op.drop_column("accounts", "cv_language")
    op.alter_column(
        "accounts",
        "interface_language",
        new_column_name="preferred_language",
        existing_type=sa.String(length=5),
        existing_nullable=False,
        existing_server_default="en",
    )
