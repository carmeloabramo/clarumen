from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )

    title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    company: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    location: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    source_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    raw_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    normalized_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    comp_min: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    comp_max: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="to_assess")
    energy_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fit_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tier: Mapped[str | None] = mapped_column(String(2), nullable=True)
    cv_variant_used: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # CSS template of the last tailored-CV render (migration 0166). Read by
    # the cover-letter renderer so the letter matches the CV's typography;
    # NULL = CV never rendered → cover letter falls back to modern_minimalist.
    cv_template_used: Mapped[str | None] = mapped_column(String(40), nullable=True)

    tailored_cv_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tailored_cv_pdf_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    tailored_cv_docx_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Page count of the last rendered tailored-CV PDF (template-accurate,
    # measured at render). NULL = not yet rendered / invalidated by an edit.
    # Drives the >2-page warning + condense action.
    tailored_cv_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Per-role tailoring placement overrides (migration 0153):
    # {"<career_role_id>": "main" | "other" | "exclude"}; absent id = Auto.
    # Set from the TailoringView panel; tailor + condense re-runs honor it.
    role_placements: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    assessment_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    assessment_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    interview_prep_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cover_letter_md: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_letter_pdf_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_letter_docx_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Language the letter was generated in (migration 0168): target_language
    # override or the account's cv_language at generation time. Localizes the
    # renderer's sign-off; NULL = legacy letter → detected_language fallback.
    cover_letter_language: Mapped[str | None] = mapped_column(String(5), nullable=True)
    detected_language: Mapped[str | None] = mapped_column(String(5), nullable=True)

    # Assessment lifecycle (migration 0060). Auto-fire on POST /jobs means
    # the row is born in `pending` and progresses pending → running →
    # succeeded/failed in the background. CHECK constraint at the DB layer
    # enforces the enum; ORM doesn't try to.
    assessment_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="pending"
    )
    assessment_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    assessment_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    assessment_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
    applied_at: Mapped[datetime | None] = mapped_column(nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Composite indexes added by migration 0102 (Bucket B B9). The primary
    # list endpoint orders by created_at desc within account scope; the
    # second covers the status-filter path at `api/jobs.py:152`. Both also
    # cover bare `WHERE account_id = ?` via leftmost-prefix, so there is
    # no separate single-column FK index needed.
    __table_args__ = (
        Index("ix_jobs_account_created", "account_id", "created_at"),
        Index("ix_jobs_account_status", "account_id", "status"),
    )


class JobEvent(Base):
    __tablename__ = "job_events"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    payload_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
