"""add preferred_language to accounts + detected_language to jobs

Revision ID: 0026
Revises: 0025
Create Date: 2026-05-13

First migration of the i18n workstream (EN+IT+ES+FR).

NOTE: ``accounts.preferred_language`` was renamed to ``accounts.interface_language``
in migration 0028, which also added a separate ``accounts.cv_language`` column.
``jobs.detected_language`` is still present but its semantic role was revised by
0028 — it no longer auto-drives tailoring / cover-letter output. The frontend
uses it to trigger a per-job language-confirmation modal when it differs from
the account's ``cv_language``.

- ``accounts.preferred_language`` VARCHAR(5) NOT NULL DEFAULT 'en'.
  The user's chosen UI + LLM-response language for personal artefacts
  (coach / assessor / interview prep / cv splitter). Selected at signup,
  editable in Settings. Existing accounts are backfilled to 'en' via the
  server_default.

- ``jobs.detected_language`` VARCHAR(5) NULL.
  Auto-detected from the JD text when the job is created (set by the
  normalizer once 0027 extends its output schema). Drives translation at
  tailoring / cover-letter time so the output matches the JD's language
  even when the candidate's preferred language differs. Existing jobs
  stay NULL — no historical detection.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "preferred_language",
            sa.String(length=5),
            nullable=False,
            server_default="en",
        ),
    )
    op.add_column(
        "jobs",
        sa.Column("detected_language", sa.String(length=5), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("jobs", "detected_language")
    op.drop_column("accounts", "preferred_language")
