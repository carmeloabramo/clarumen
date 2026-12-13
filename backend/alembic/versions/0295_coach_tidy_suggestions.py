"""coach tidy-up suggestions: 'tidy' proposal source + coach_tidy_addendum prompt

Revision ID: 0295
Revises: 0294
Create Date: 2026-12-13

MCP plan PR 13. When a career coach session opens, `services/coach_tidy.py`
files up to three tidy-up cards (duplicate job, stale note, unanswered
preference suggestion) as pending proposals with `source='tidy'`.

- Widens `coach_extraction_proposals_source_check` to allow 'tidy'.
- Seeds a NEW prompt kind `coach_tidy_addendum` (v1), appended to the coach
  system prompt only on turns where the session has open tidy cards. No
  existing prompt is edited, so a session without cards gets today's prompt
  byte for byte. Owner sign-off on the wording: prompt sign-off #3 of the
  MCP build plan.
- Model NULL: an addendum rides on `coach_system`, it is not its own call.

Forward-only in production; downgrade restores the constraint (deleting any
tidy rows first) and removes the prompt.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0295"
down_revision: str | None = "0294"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND_NEW = "coach_tidy_addendum"

_TIDY_ADDENDUM_V1 = """TIDY-UP CARDS
Clarumen found a few things in this person's records that may need tidying, listed below. Each one is already on a card they can accept or dismiss under the chat; you never change anything yourself.

How to raise them:
- Only once in the session, in one short sentence, at a natural pause: after you have answered what they came for, or when they say they are done. Never in your first reply if they arrived with something specific, and never in a turn about distress, a crisis or a hard decision.
- Name the count and the kind in plain words, e.g. "By the way, I noticed the same Adyen role is saved twice and there's an old note you may not need. There are cards for both under the chat if you want to tidy up." Don't read the list out item by item.
- If they ask about one, describe it from the list and point to its card. Don't argue for removing anything: keeping it is a fine answer.
- If they ignore it or say not now, drop it for the rest of the session.
- Never mention cards, tidy-up or this list if the list below is empty or missing."""


def upgrade() -> None:
    op.drop_constraint(
        "coach_extraction_proposals_source_check", "coach_extraction_proposals", type_="check"
    )
    op.create_check_constraint(
        "coach_extraction_proposals_source_check",
        "coach_extraction_proposals",
        "source IN ('extractor', 'user_saved', 'tidy')",
    )

    bind = op.get_bind()
    existing = bind.execute(
        sa.text("SELECT id FROM prompt_templates WHERE kind = :k"), {"k": _KIND_NEW}
    ).scalar()
    if existing is None:
        template_id = bind.execute(
            sa.text(
                "INSERT INTO prompt_templates (id, kind, content, version) "
                "VALUES (gen_random_uuid(), :k, :c, 1) RETURNING id"
            ),
            {"k": _KIND_NEW, "c": _TIDY_ADDENDUM_V1},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions "
                "(id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c) "
                "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
            ),
            {"tid": template_id, "k": _KIND_NEW, "c": _TIDY_ADDENDUM_V1},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE kind = :k"), {"k": _KIND_NEW}
    )
    bind.execute(sa.text("DELETE FROM prompt_templates WHERE kind = :k"), {"k": _KIND_NEW})
    bind.execute(sa.text("DELETE FROM coach_extraction_proposals WHERE source = 'tidy'"))
    op.drop_constraint(
        "coach_extraction_proposals_source_check", "coach_extraction_proposals", type_="check"
    )
    op.create_check_constraint(
        "coach_extraction_proposals_source_check",
        "coach_extraction_proposals",
        "source IN ('extractor', 'user_saved')",
    )
