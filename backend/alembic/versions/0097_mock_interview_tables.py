"""mock-interview MVP — sessions + turns + lifetime quota counter (Bucket A A18)

Revision ID: 0097
Revises: 0096
Create Date: 2026-05-27

Pre-UAT readiness ship (`docs/15-uat-readiness-assessment.md` Bucket A A18 +
the May 26 competitive feature audit). Closes the most-damaging
"best-in-market" gap identified by Lens 7: every relevant competitor
(Yoodli, Final Round AI, Career.io, Teal) ships at least async mock-interview
practice; Clarumen's interview prep was a static markdown page.

Text-only MVP — JD + master CV slot context in, 3 STAR-suitable questions
out, one feedback pass per answer (score 1-5 + STAR-completeness +
recruiter-readback + gaps). Voice / video deferred to a follow-up ship
that requires audio capture, transcription, and streaming.

Schema:

  mock_interview_sessions(
    id                    uuid PRIMARY KEY,
    account_id            uuid FK accounts.id ON DELETE CASCADE,
    job_id                uuid FK jobs.id     ON DELETE CASCADE NULL,
    status                text NOT NULL CHECK in {'open','completed','abandoned'},
    current_question_idx  int  NOT NULL DEFAULT 0,
    language              text NOT NULL DEFAULT 'en',
    created_at            timestamptz NOT NULL DEFAULT now(),
    completed_at          timestamptz NULL
  )

  mock_interview_turns(
    id            uuid PRIMARY KEY,
    session_id    uuid FK mock_interview_sessions.id ON DELETE CASCADE,
    idx           int NOT NULL CHECK 0..=10,
    question      text NOT NULL,
    answer        text NULL,
    feedback_json jsonb NULL,
    score         int NULL CHECK 1..=5,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE(session_id, idx)
  )

Indexes:
  - mock_interview_sessions(account_id, created_at DESC) — per-account history
  - mock_interview_turns(session_id, idx)               — UNIQUE doubles as index

Quota: free tier 1 / lifetime as a wow-trigger (mirrors the free
coach-session decision); paid unlimited. Adds:

  accounts.lifetime_mock_interviews int NOT NULL DEFAULT 0

Lifetime, not monthly, on purpose: a single high-quality mock with three
questions + per-question feedback runs ~€0.08 on Sonnet 4.6 — sustainable
once-per-account as conversion bait, unsustainable monthly. The Pro tier
removes the cap entirely.

Downgrade drops all three additions cleanly. No data migration needed
(no rows exist yet on first deploy).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision: str = "0097"
down_revision: str | None = "0096"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column(
            "lifetime_mock_interviews",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.create_table(
        "mock_interview_sessions",
        sa.Column("id", UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column(
            "current_question_idx",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("language", sa.String(5), nullable=False, server_default="en"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "status IN ('open', 'completed', 'abandoned')",
            name="ck_mock_interview_sessions_status",
        ),
    )
    op.create_index(
        "ix_mock_interview_sessions_account_created",
        "mock_interview_sessions",
        ["account_id", sa.text("created_at DESC")],
    )

    op.create_table(
        "mock_interview_turns",
        sa.Column("id", UUID(as_uuid=True), nullable=False),
        sa.Column("session_id", UUID(as_uuid=True), nullable=False),
        sa.Column("idx", sa.Integer(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("feedback_json", JSONB(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["mock_interview_sessions.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "idx", name="uq_mock_interview_turns_session_idx"),
        sa.CheckConstraint("idx >= 0 AND idx <= 10", name="ck_mock_interview_turns_idx"),
        sa.CheckConstraint(
            "score IS NULL OR (score >= 1 AND score <= 5)",
            name="ck_mock_interview_turns_score",
        ),
    )


def downgrade() -> None:
    op.drop_table("mock_interview_turns")
    op.drop_index(
        "ix_mock_interview_sessions_account_created",
        table_name="mock_interview_sessions",
    )
    op.drop_table("mock_interview_sessions")
    op.drop_column("accounts", "lifetime_mock_interviews")
