"""user-named CV slots: rename variant values and refresh assessment prompt

Revision ID: 0004
Revises: 0003
Create Date: 2026-05-08

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Hardcoded copy of the new assessment prompt — kept inline so the migration is
# self-contained and reproducible regardless of future seed.py changes.
NEW_ASSESSMENT_PROMPT = """Assess this role brutally honestly using the candidate's full strategy library (up to 3 master CVs, achievement library, positioning doc).

The candidate has up to 3 CV slots: slot_1, slot_2, slot_3. Each slot may have a user-defined title and content; some slots may be empty. Pick whichever non-empty slot best fits the role.

Produce JSON ONLY in this shape:
{
  "overall": {
    "fit_score": int 1-10,
    "tier": "A" | "B" | "C",
    "recommended_cv_slot": "slot_1" | "slot_2" | "slot_3",
    "apply_recommendation": "apply" | "skip" | "stretch",
    "rationale": string
  },
  "matches": [
    {
      "requirement": string,
      "strength": "strong" | "moderate" | "weak",
      "evidence": [
        {
          "source": string,
          "quote": string,
          "talking_point": string
        }
      ]
    }
  ],
  "gaps": [
    {
      "requirement": string,
      "severity": "blocker" | "soft" | "nice_to_have",
      "what_is_missing": string,
      "mitigation": string
    }
  ],
  "hidden_signals": [string, ...],
  "energy_alignment": "high" | "medium" | "low"
}

Cite specific quotes from the master CVs and achievements. Be direct. If gaps are blockers, say "skip"."""


def upgrade() -> None:
    op.execute(
        "UPDATE master_cvs SET variant = 'slot_1' WHERE variant = 'transformation'"
    )
    op.execute("UPDATE master_cvs SET variant = 'slot_2' WHERE variant = 'systems'")
    op.execute("UPDATE master_cvs SET variant = 'slot_3' WHERE variant = 'product'")

    op.execute(
        "UPDATE jobs SET cv_variant_used = 'slot_1' WHERE cv_variant_used = 'transformation'"
    )
    op.execute(
        "UPDATE jobs SET cv_variant_used = 'slot_2' WHERE cv_variant_used = 'systems'"
    )
    op.execute(
        "UPDATE jobs SET cv_variant_used = 'slot_3' WHERE cv_variant_used = 'product'"
    )

    # Refresh the assessment prompt for every profile so the LLM emits
    # recommended_cv_slot instead of recommended_cv_variant.
    bind = op.get_bind()
    bind.execute(
        sa.text("UPDATE prompt_templates SET content = :c WHERE kind = 'assessment'"),
        {"c": NEW_ASSESSMENT_PROMPT},
    )


def downgrade() -> None:
    op.execute(
        "UPDATE master_cvs SET variant = 'transformation' WHERE variant = 'slot_1'"
    )
    op.execute("UPDATE master_cvs SET variant = 'systems' WHERE variant = 'slot_2'")
    op.execute("UPDATE master_cvs SET variant = 'product' WHERE variant = 'slot_3'")

    op.execute(
        "UPDATE jobs SET cv_variant_used = 'transformation' WHERE cv_variant_used = 'slot_1'"
    )
    op.execute(
        "UPDATE jobs SET cv_variant_used = 'systems' WHERE cv_variant_used = 'slot_2'"
    )
    op.execute(
        "UPDATE jobs SET cv_variant_used = 'product' WHERE cv_variant_used = 'slot_3'"
    )
