"""revert the 15 Sonnet-pinned prompts from claude-sonnet-5 to claude-sonnet-4-6

Revision ID: 0188
Revises: 0187
Create Date: 2026-08-05

Reverses migration 0184 (which bumped Sonnet 4.6 -> Sonnet 5) for the
fifteen prompt_templates.kind rows it pinned. Product decision
(2026-08-05): these agents run on claude-sonnet-4-6 again. The Opus
default (agents/__init__.py::_default_model, NULL-model rows) is NOT
touched here -- this migration only reverts the explicit Sonnet pins.

Idempotent, same pattern as 0184 / 0179: each UPDATE matches
`model = :old`, so re-running after a manual /admin/prompts edit (which
may have set a different model) is a no-op and never clobbers a runtime
override.

Forward-only in production. Downgrade restores new->old only where the
row still holds the value this migration set (i.e. re-applies the 0184
bump), so 0188.downgrade() == 0184.upgrade() for these rows.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0188"
down_revision: str | None = "0187"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# kind -> (old model, new model). "old" is the value 0184 set
# (claude-sonnet-5); "new" is the revert target (claude-sonnet-4-6). The
# fifteen kinds are exactly those 0184 touched.
_PINS: dict[str, tuple[str, str]] = {
    "career_brief_compose": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "enrich_clean": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "linkedin_extract": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "achievements_extract": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "career_base_extract": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "normalize_ad": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "assessment": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "cv_splitter": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "tailoring": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "cover_letter": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "linkedin": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "interview_prep": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "interview_mock_questions": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "interview_mock_feedback": ("claude-sonnet-5", "claude-sonnet-4-6"),
    "coach_extractor": ("claude-sonnet-5", "claude-sonnet-4-6"),
}


def upgrade() -> None:
    for kind, (old, new) in _PINS.items():
        op.execute(
            sa.text(
                "UPDATE prompt_templates SET model = :new "
                "WHERE kind = :k AND model = :old"
            ).bindparams(new=new, k=kind, old=old)
        )


def downgrade() -> None:
    for kind, (old, new) in _PINS.items():
        op.execute(
            sa.text(
                "UPDATE prompt_templates SET model = :old "
                "WHERE kind = :k AND model = :new"
            ).bindparams(k=kind, old=old, new=new)
        )
