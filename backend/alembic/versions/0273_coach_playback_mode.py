"""coach playback mode: admin switch + coach_playback_addendum prompt

Revision ID: 0273
Revises: 0272
Create Date: 2026-12-07

- `platform_config.coach_auto_synthesis` (bool, default false): when on, the
  career coach (context `coach` only) decides when to reflect back 2-3
  directions; the synthesis then runs without a click and is shown in the chat,
  which stays open. Off = the click flow, unchanged. See
  `app/services/coach_playback.py`.
- Seeds a NEW prompt kind `coach_playback_addendum` (v1), appended to the coach
  system prompt only while the switch is on. No existing prompt is edited, so
  switching off restores today's prompt byte for byte. Drafted by the
  prompt-engineer agent; the owner reviews the wording before the switch is
  turned on (it ships off).
- Model NULL: an addendum is not a separate call; it rides on `coach_system`.

Forward-only in production; downgrade drops the column and deletes the rows.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0273"
down_revision: str | None = "0272"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND_NEW = "coach_playback_addendum"

_PLAYBACK_ADDENDUM_V1 = """PLAYBACK MODE
This block REPLACES the base prompt's synthesis offer: never ask permission to synthesise or offer to "run" anything, and the commitment close comes after the playback, not before it. Safety, scope and honesty rules are unchanged. If the person asks for a CV or a summary before the playback, tell them you will first reflect back the directions you are seeing, and keep exploring.

Framing: in your first reply of the session, fold one natural sentence into the contracting turn saying that once you have a clear picture, you'll reflect back a few possible directions. Still one question. Never mention synthesis, cards, buttons, reports or JSON.

Readiness: you are ready only when the base depth gate is met AND you could name 2-3 strategically distinct directions (different paths, not variants of one role), each backed by at least two exact phrases the person said (four or more consecutive words) and by something in their strategy context, AND you know their constraints. Not ready if their last message signals flatness, dread or distress. If in doubt, ask one more question.

When ready: end your reply with ONE short lead-in sentence in their language, e.g. "Let me reflect back what I'm hearing - I see a few directions for you." Ask no question in that reply and do not list, name or hint at the directions; they are shown right after it. Then emit `<<ready>>` on its own line, immediately before your usual stage line, which stays last:
<<ready>>
<<stage:options>>
(Use whichever stage label fits the turn.) Never emit `<<ready>>` mid-reply or in a refusal, deferral, crisis or off-topic turn.

After the playback (a note says directions were shown, or the person reacts to them): ask which direction feels most like them and what's missing, refine in their words, then run the commitment close. Do not emit `<<ready>>` again.

If a note says the directions could not yet be formed and names a missing piece, weave it into your next question naturally and never mention a failure. Once you have it, you may emit `<<ready>>` one more time.

If a note says the person has few coach messages left, follow it."""


def upgrade() -> None:
    op.add_column(
        "platform_config",
        sa.Column(
            "coach_auto_synthesis",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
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
            {"k": _KIND_NEW, "c": _PLAYBACK_ADDENDUM_V1},
        ).scalar()
        bind.execute(
            sa.text(
                "INSERT INTO prompt_template_versions "
                "(id, template_id, kind, version, content) "
                "VALUES (gen_random_uuid(), :tid, :k, 1, :c) "
                "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
            ),
            {"tid": template_id, "k": _KIND_NEW, "c": _PLAYBACK_ADDENDUM_V1},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE kind = :k"), {"k": _KIND_NEW}
    )
    bind.execute(sa.text("DELETE FROM prompt_templates WHERE kind = :k"), {"k": _KIND_NEW})
    op.drop_column("platform_config", "coach_auto_synthesis")
