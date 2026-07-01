"""bump the 15 Sonnet-pinned prompts from claude-sonnet-4-6 to claude-sonnet-5

Revision ID: 0184
Revises: 0183
Create Date: 2026-07-01

Model version bump: Sonnet 4.6 -> Sonnet 5, Opus 4.7 -> Opus 4.8 (see
docs/13-decisions.md ADR). This migration only touches the fifteen
prompt_templates.kind rows that carry an explicit claude-sonnet-4-6 pin
(verified against migration history 0053 / 0066 / 0074 / 0098 / 0179 --
no kind is currently pinned to claude-opus-4-7 at the row level, so this
migration needs no opus row). Opus-default agents (model IS NULL,
including cv_composer -- held on the NULL/Opus path since 0179) pick up
Opus 4.8 automatically once agents/__init__.py::_default_model()'s
literal is bumped in the same deploy; no migration action needed for them.

coach_extractor's row is display-only in /admin/prompts -- the actual
Python agent (agents/coach_extractor.py::EXTRACTOR_MODEL) bypasses this
column entirely -- but the row is bumped here too so the admin UI doesn't
show a stale model string next to the live constant.

Idempotent, same pattern as 0179: each UPDATE matches `model = :old`, so
re-running after a manual /admin/prompts edit (which may have set a
different model) is a no-op and never clobbers a runtime override.

Forward-only in production. Downgrade reverses new->old, only where the
row still holds the new value this migration set.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0184"
down_revision: str | None = "0183"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# kind -> (old model, new model). All fifteen kinds share the same old
# value today; keeping (old, new) per-row keeps each entry
# self-documenting and the pattern extensible.
_PINS: dict[str, tuple[str, str]] = {
    "career_brief_compose": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "enrich_clean": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "linkedin_extract": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "achievements_extract": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "career_base_extract": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "normalize_ad": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "assessment": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "cv_splitter": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "tailoring": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "cover_letter": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "linkedin": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "interview_prep": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "interview_mock_questions": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "interview_mock_feedback": ("claude-sonnet-4-6", "claude-sonnet-5"),
    "coach_extractor": ("claude-sonnet-4-6", "claude-sonnet-5"),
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
