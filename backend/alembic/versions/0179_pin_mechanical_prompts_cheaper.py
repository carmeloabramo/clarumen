"""pin five Opus-default prompts to cheaper models (cost review 2026-06-19)

Revision ID: 0179
Revises: 0178
Create Date: 2026-06-19

Cost-reduction pass before the friends-and-family launch (see the
2026-06-19 ADR in docs/13-decisions.md). The model-routing review found
five prompt kinds still composing on the Opus 4.7 default
(`prompt_templates.model IS NULL`) despite being mechanical
classification / extraction work where Opus reasoning depth is wasted:

  - intent_classifier    -> claude-haiku-4-5-20251001
        Pure intent classification on a hot path (runs every coach turn);
        the twin of topic_classifier, which is already Haiku.
  - enrich_clean         -> claude-sonnet-4-6
  - linkedin_extract     -> claude-sonnet-4-6
  - achievements_extract -> claude-sonnet-4-6
  - career_base_extract  -> claude-sonnet-4-6
        Structured cleanup / one-shot extraction. Sonnet not Haiku because
        career_base_extract now also pulls education + credentials +
        contact (0110/0120/0121), so it carries more structure than a
        flat classifier.

The coaching core (coach_system + the three synthesis kinds) stays on
Opus deliberately -- that is the product's reasoning differentiator.
cv_composer is held for a separate quality spot-check before any switch.

Idempotent, same pattern as 0066: each UPDATE matches `model IS NULL`,
so re-running after a manual /admin/prompts edit (which may have set a
different model) is a no-op and never clobbers a runtime override. No
_KIND / content change, so the prompt chain-drift guard does not apply
(mirrors 0066).

Forward-only in production. Downgrade resets the five rows to model=NULL,
only where they still hold the value this migration set.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0179"
down_revision: str | None = "0178"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# kind -> target model. Haiku for the pure classifier; Sonnet for the
# extraction / cleanup prompts. See the module docstring for per-kind
# rationale. Literals kept in sync with app.agents.HAIKU_MODEL and the
# pricing table in app/agents/pricing.py.
_PINS: dict[str, str] = {
    "intent_classifier": "claude-haiku-4-5-20251001",
    "enrich_clean": "claude-sonnet-4-6",
    "linkedin_extract": "claude-sonnet-4-6",
    "achievements_extract": "claude-sonnet-4-6",
    "career_base_extract": "claude-sonnet-4-6",
}


def upgrade() -> None:
    for kind, model in _PINS.items():
        op.execute(
            sa.text(
                "UPDATE prompt_templates SET model = :m "
                "WHERE kind = :k AND model IS NULL"
            ).bindparams(m=model, k=kind)
        )


def downgrade() -> None:
    for kind, model in _PINS.items():
        op.execute(
            sa.text(
                "UPDATE prompt_templates SET model = NULL "
                "WHERE kind = :k AND model = :m"
            ).bindparams(k=kind, m=model)
        )
