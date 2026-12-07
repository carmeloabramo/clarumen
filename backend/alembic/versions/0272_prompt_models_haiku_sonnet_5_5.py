"""pin every prompt to Haiku 5.5 or Sonnet 5.5 (OpenRouter switch, step 2)

Revision ID: 0272
Revises: 0271
Create Date: 2026-12-07

Model choice from the Model lab (docs/13-decisions.md, 2026-12-06 entries):
- claude-haiku-5-5: 14 small-class kinds;
- claude-sonnet-5-5: medium and large kinds, plus two small kinds that stay
  on Sonnet (enrich_clean translated an English CV on Haiku 5.5;
  coach_extractor missed a fact in 1 of 3 runs). No prompt runs on Opus.
The six large kinds that were NULL (Opus default) are pinned explicitly.

Only rows still holding a value this platform set (NULL or a Claude logical
name) are changed: an OpenRouter slug set in Admin -> Prompts is a deliberate
choice and is left alone; the post-check prints any kind it skipped.
`coach_*_addendum` kinds are not separate calls and are not touched.

On a Bedrock rollback the 5.5 names map to Haiku 4.5 / Sonnet 4.6
(agents/__init__.py::_BEDROCK_MODEL_MAP_DEFAULT).

Forward-only in production. Downgrade restores the pre-0272 value, only
where the row still holds the value this migration set. That value is the
one the migration history leaves per kind (PINS), not a per-row snapshot: a
row that held another Claude name before 0272 comes back as the PINS value.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0272"
down_revision: str | None = "0271"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

HAIKU = "claude-haiku-5-5"
SONNET = "claude-sonnet-5-5"
_H45 = "claude-haiku-4-5-20251001"
_S46 = "claude-sonnet-4-6"

# kind -> (value before 0272, value after). The "before" column is what the
# migration history leaves (0188 / 0236 / 0074); downgrade restores it.
PINS: dict[str, tuple[str | None, str]] = {
    # Small class on Haiku already -> Haiku 5.5.
    "safety_distress": (_H45, HAIKU),
    "topic_classifier": (_H45, HAIKU),
    "intent_classifier": (_H45, HAIKU),
    "cv_provenance": (_H45, HAIKU),
    "role_summary_restructurer": (_H45, HAIKU),
    "coach_commitment_extract": (_H45, HAIKU),
    "coach_memory_compact_ops": (_H45, HAIKU),
    "coach_session_wrapup": (_H45, HAIKU),
    "profile_consolidate": (_H45, HAIKU),
    # Small class on Sonnet 4.6 -> Haiku 5.5 (passed the completeness cases).
    "achievements_extract": (_S46, HAIKU),
    "career_base_extract": (_S46, HAIKU),
    "cv_splitter": (_S46, HAIKU),
    "linkedin_extract": (_S46, HAIKU),
    "normalize_ad": (_S46, HAIKU),
    # Small-class exceptions -> Sonnet 5.5.
    "enrich_clean": (_S46, SONNET),
    "coach_extractor": (_S46, SONNET),
    # Medium.
    "tailoring": (_S46, SONNET),
    "cover_letter": (_S46, SONNET),
    "cv_composer": (_S46, SONNET),
    "interview_prep": (_S46, SONNET),
    "interview_mock_questions": (_S46, SONNET),
    "interview_mock_feedback": (_S46, SONNET),
    "linkedin": (_S46, SONNET),
    "career_brief_compose": (_S46, SONNET),
    # Large.
    "assessment": (_S46, SONNET),
    "coach_system": (None, SONNET),
    "coach_synthesis": (None, SONNET),
    "coach_negotiation_synthesis": (None, SONNET),
    "coach_offer_decision_synthesis": (None, SONNET),
    "coach_promotion_synthesis": (None, SONNET),
    "coach_role_fit_synthesis": (None, SONNET),
}

# Values this platform has ever set itself; anything else (a vendor/model
# slug) was chosen in Admin -> Prompts and is kept.
_PLATFORM_VALUES = (
    _H45, "claude-haiku-4-5", _S46, "claude-sonnet-5",
    "claude-opus-4-8", "claude-opus-4-7", "claude-opus-4-6",
)


def upgrade() -> None:
    bind = op.get_bind()
    for kind, (_old, new) in PINS.items():
        bind.execute(
            sa.text(
                "UPDATE prompt_templates SET model = :new "
                "WHERE kind = :k AND (model IS NULL OR model IN :platform)"
            ).bindparams(sa.bindparam("platform", expanding=True)),
            {"new": new, "k": kind, "platform": list(_PLATFORM_VALUES)},
        )
    rows = bind.execute(
        sa.text("SELECT kind, model FROM prompt_templates WHERE kind IN :kinds")
        .bindparams(sa.bindparam("kinds", expanding=True)),
        {"kinds": list(PINS)},
    ).all()
    skipped = {k: m for k, m in rows if m != PINS[k][1]}
    if skipped:
        print(f"0272: kept an Admin-set model for {skipped}")


def downgrade() -> None:
    bind = op.get_bind()
    for kind, (old, new) in PINS.items():
        bind.execute(
            sa.text("UPDATE prompt_templates SET model = :old WHERE kind = :k AND model = :new"),
            {"old": old, "new": new, "k": kind},
        )
