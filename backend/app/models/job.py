from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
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
    # NULL = CV never rendered → cover letter falls back to executive_bold.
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
    # Home next steps (migration 0281): "done for now" hides this job's next
    # step until this time. Cleared on any status change.
    next_step_snoozed_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
    applied_at: Mapped[datetime | None] = mapped_column(nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(nullable=True)

    # Outcome record (migration 0201, plan Step 1). Who decided, on a job
    # that reached a terminal column — the signal the coach and the
    # assessor never had. `rejected`: passed | withdrew (candidate) /
    # no_reply | after_cv | after_interview (employer); `offer`:
    # accepted | declined. Pairing rules live in services/job_outcomes.py;
    # the DB only pins the vocabulary. Cleared when the job leaves the
    # terminal column (a re-opened job has no outcome).
    outcome_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Only with `passed`: fit | compensation | location | energy | timing | other.
    pass_driver: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # <= 200 chars (Pydantic), user-authored, passes injection_filter.
    outcome_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome_recorded_at: Mapped[datetime | None] = mapped_column(nullable=True)
    # Claim provenance (migration 0202, plan Step 3): the verifier's read of
    # the tailored CV — one row per Experience bullet with the evidence item
    # it traces to (or null), confidence, and an `overreach` flag. Keyed to
    # the checked markdown by sha256; the API derives `cv_provenance_stale`.
    cv_provenance: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # Composite indexes added by migration 0102 (Bucket B B9). The primary
    # list endpoint orders by created_at desc within account scope; the
    # second covers the status-filter path at `api/jobs.py:152`. Both also
    # cover bare `WHERE account_id = ?` via leftmost-prefix, so there is
    # no separate single-column FK index needed.
    __table_args__ = (
        Index("ix_jobs_account_created", "account_id", "created_at"),
        Index("ix_jobs_account_status", "account_id", "status"),
        CheckConstraint(
            "outcome_reason IS NULL OR outcome_reason IN ('passed','withdrew','no_reply',"
            "'after_cv','after_interview','accepted','declined')",
            name="jobs_outcome_reason_check",
        ),
        CheckConstraint(
            "pass_driver IS NULL OR pass_driver IN ('fit','compensation','location',"
            "'energy','timing','other')",
            name="jobs_pass_driver_check",
        ),
        CheckConstraint(
            "assessment_status IN ('idle','pending','running','succeeded','failed')",
            name="jobs_assessment_status_check",
        ),
        Index(
            "ix_jobs_assessment_inflight",
            "account_id",
            "assessment_status",
            postgresql_where=text("assessment_status IN ('pending', 'running')"),
        ),
    )


class JobEvent(Base):
    __tablename__ = "job_events"
    __table_args__ = (
        Index("ix_job_events_job_id", "job_id"),
        Index("ix_job_events_job_type_created", "job_id", "event_type", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    payload_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
