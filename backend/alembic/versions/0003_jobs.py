"""jobs and job_events

Revision ID: 0003
Revises: 0002
Create Date: 2026-05-08

"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("profile_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("title", sa.String(300), nullable=False, server_default=""),
        sa.Column("company", sa.String(200), nullable=False, server_default=""),
        sa.Column("location", sa.String(200), nullable=False, server_default=""),
        sa.Column("source_url", sa.Text, nullable=False, server_default=""),
        sa.Column("raw_text", sa.Text, nullable=False, server_default=""),
        sa.Column("normalized_json", postgresql.JSONB, nullable=True),
        sa.Column("comp_min", sa.Numeric(12, 2), nullable=True),
        sa.Column("comp_max", sa.Numeric(12, 2), nullable=True),
        sa.Column("currency", sa.String(8), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="to_assess"),
        sa.Column("energy_rating", sa.Integer, nullable=True),
        sa.Column("fit_score", sa.Integer, nullable=True),
        sa.Column("tier", sa.String(2), nullable=True),
        sa.Column("cv_variant_used", sa.String(40), nullable=True),
        sa.Column("tailored_cv_md", sa.Text, nullable=False, server_default=""),
        sa.Column("tailored_cv_pdf_path", sa.Text, nullable=True),
        sa.Column("assessment_json", postgresql.JSONB, nullable=True),
        sa.Column("assessment_md", sa.Text, nullable=False, server_default=""),
        sa.Column("interview_prep_md", sa.Text, nullable=False, server_default=""),
        sa.Column("notes", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_jobs_profile_status", "jobs", ["profile_id", "status"])

    op.create_table(
        "job_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("job_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("payload_json", postgresql.JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("job_events")
    op.drop_index("ix_jobs_profile_status", table_name="jobs")
    op.drop_table("jobs")
