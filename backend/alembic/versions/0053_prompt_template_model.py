"""prompt_templates.model + thinking_effort — per-prompt model routing

Revision ID: 0053
Revises: 0052
Create Date: 2026-05-16

Adds two nullable columns to prompt_templates so admins can override
the model (Opus / Sonnet / Haiku) and adaptive-thinking effort (low /
medium / high) per prompt kind via /admin/prompts, without a redeploy.
NULL on either column means "use the system default" — for `model`
that's the LLM_MODEL env var (claude-opus-4-7); for `thinking_effort`
that's no output_config.effort sent at all (the model uses its own
defaults, which for Opus 4.7 means "do not think unless asked").

Backfill in two passes:
  1. The seven prompts the May 16 audit identified as Opus-overkill
     (structured extraction + pattern-following generation) move to
     claude-sonnet-4-6.
  2. The eight prompts that previously opted into extended thinking
     via the thinking_budget parameter migrate that intent to the new
     thinking_effort column (high / medium / low). After this ship,
     thinking_budget is dropped from call() entirely.

NOTE: `assessment` appears in BOTH backfill passes — it's intentionally
routed to Sonnet 4.6 AND gets thinking_effort='medium'. Sonnet supports
adaptive thinking just like Opus does; the assessor needs structured
rubric reasoning that benefits from a thinking pass even on the cheaper
model. Don't "deduplicate" this — both columns matter independently.

The four hardcoded-model agents (safety, topic_classifier,
role_summary_restructurer, coach_extractor) bypass the routing system
entirely so these columns are irrelevant for them.

Forward-only in production. Downgrade drops both columns.
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "prompt_templates",
        sa.Column("model", sa.String(100), nullable=True),
    )
    op.add_column(
        "prompt_templates",
        sa.Column("thinking_effort", sa.String(20), nullable=True),
    )

    # Pass 1: Sonnet model override for the seven Opus-overkill prompts.
    # Each UPDATE is a no-op if the kind isn't seeded yet (idempotent).
    # NOTE on kind names: the normalizer agent reads kind='normalize_ad'
    # and the assessor agent reads kind='assessment' — not 'normalizer'
    # / 'assessor'. Use the kind strings the agents actually look up.
    sonnet_kinds = [
        "normalize_ad",
        "assessment",
        "cv_splitter",
        "tailoring",
        "cover_letter",
        "linkedin",
        "interview_prep",
    ]
    for kind in sonnet_kinds:
        op.execute(
            sa.text(
                "UPDATE prompt_templates SET model = 'claude-sonnet-4-6' "
                "WHERE kind = :k"
            ).bindparams(k=kind)
        )

    # Pass 2: thinking_effort for the eight prompts that previously
    # opted into extended thinking. The three synthesis prompts get
    # "high" (deepest career reasoning Clarumen does); the rest get
    # "medium" or "low" by output bound.
    # NOTE: `assessment` is in both passes by design — Sonnet 4.6
    # supports adaptive thinking, and the assessor's structured rubric
    # benefits from a thinking pass even on the cheaper model. The two
    # columns are independent dimensions of the routing.
    effort_by_kind = {
        "coach_synthesis": "high",
        "coach_offer_decision_synthesis": "high",
        "coach_promotion_synthesis": "high",
        "assessment": "medium",
        "cv_composer": "medium",
        "cover_letter": "medium",
        "interview_prep": "medium",
        "cv_splitter": "low",
    }
    for kind, effort in effort_by_kind.items():
        op.execute(
            sa.text(
                "UPDATE prompt_templates SET thinking_effort = :e "
                "WHERE kind = :k"
            ).bindparams(k=kind, e=effort)
        )


def downgrade() -> None:
    op.drop_column("prompt_templates", "thinking_effort")
    op.drop_column("prompt_templates", "model")
