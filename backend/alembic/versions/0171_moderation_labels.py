"""moderation_labels table + agent_refusals session/context columns

Revision ID: 0171
Revises: 0170
Create Date: 2026-06-16

Guardrail feedback loop (docs/13-decisions.md, 2026-06-16). An admin
triaging /admin/moderation marks each flagged case `safe` (false positive)
or `unsafe` (confirmed). Those verdicts accumulate as a labelled corpus a
human later turns into eval cases + classifier-prompt / regex refinements —
the guardrails are prompt + regex, not fine-tuned weights, so this is the
realistic "train on real data" loop.

Design points:
- One generic `moderation_labels` table across all flag sources (off-topic
  refusals, injection api-write flags, output flags, spend anomalies). The
  `source_type` / `guardrail` CHECK lists leave room for a future
  `distress` / `safety_distress` value with no schema change.
- The label row carries a denormalised `excerpt` (+ `prior_turn`) snapshot
  so a re-labelled or edited source doesn't mutate the corpus. Snapshots
  are already HTML-escaped at the source write paths.
- `account_id` is FK CASCADE (not SET NULL like the audit tables): a label
  is training fodder, not a forensics record, so it should disappear with
  the account on GDPR Art. 17 erasure rather than linger anonymised.
- `agent_refusals` gains `prior_assistant_turn` (the off-topic eval format
  needs `(prior, user, expected)` — `raw_input` alone isn't eval-ready) and
  `coach_session_id` (future "review session" linkage). Both nullable, no
  backfill.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0171"
down_revision: str | None = "0170"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "moderation_labels",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("source_type", sa.Text, nullable=False),
        # Nullable: a future ephemeral source (distress) may have no row to
        # point at. The unique index below is partial on source_id NOT NULL.
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("guardrail", sa.Text, nullable=False),
        sa.Column("verdict", sa.Text, nullable=False),
        sa.Column("excerpt", sa.Text, nullable=False),
        sa.Column("prior_turn", sa.Text, nullable=True),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column(
            "reviewed_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("accounts.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "source_type IN ('off_topic_refusal', 'api_write_flag', "
            "'output_flag', 'spend_anomaly')",
            name="ck_moderation_labels_source_type",
        ),
        sa.CheckConstraint(
            "guardrail IN ('topic_classifier', 'injection_filter', "
            "'output_filter', 'spend_anomaly')",
            name="ck_moderation_labels_guardrail",
        ),
        sa.CheckConstraint(
            "verdict IN ('safe', 'unsafe')",
            name="ck_moderation_labels_verdict",
        ),
    )
    # One label per source row; re-labelling upserts on this index.
    op.create_index(
        "uq_moderation_labels_source",
        "moderation_labels",
        ["source_type", "source_id"],
        unique=True,
        postgresql_where=sa.text("source_id IS NOT NULL"),
    )
    # Export/tuning query: pull the corpus for one guardrail + verdict.
    op.create_index(
        "ix_moderation_labels_corpus",
        "moderation_labels",
        ["guardrail", "verdict", "created_at"],
    )

    # agent_refusals: capture the conversational context off-topic eval needs,
    # plus a (future) link back to the coach session for review.
    op.add_column(
        "agent_refusals",
        sa.Column("prior_assistant_turn", sa.Text, nullable=True),
    )
    op.add_column(
        "agent_refusals",
        sa.Column(
            "coach_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("coach_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("agent_refusals", "coach_session_id")
    op.drop_column("agent_refusals", "prior_assistant_turn")
    op.drop_index("ix_moderation_labels_corpus", table_name="moderation_labels")
    op.drop_index("uq_moderation_labels_source", table_name="moderation_labels")
    op.drop_table("moderation_labels")
