"""Inbound segment lead (smoke-test for /for-coaches + /for-companies, migration 0176;
'contact' added 0178; 'waitlist' + nullable name added 0185).

A visitor on a segment marketing page (or the homepage waitlist form) submits a
lead; we persist it here (source of truth) and best-effort email the founder. The
product is single-tenant today and cannot self-serve coaches or companies — this
table measures demand before any org/tenancy work is built. There is no FK to
`accounts`: the submitter is unauthenticated and usually has no account.
"""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AccessRequest(Base):
    __tablename__ = "access_requests"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # Nullable since migration 0185: the homepage waitlist form is email-only
    # (lowest friction for a hero/nav CTA). The API layer still requires a
    # name for the other three segments — see api/leads.py's model validator.
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    # Which segment the lead came from. CHECK keeps it to the values we ship:
    # the two segment pages ('coach'/'company'), the general contact form
    # ('contact', migration 0178), and the homepage waitlist ('waitlist',
    # migration 0185).
    segment: Mapped[str] = mapped_column(String(50), nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The page slug ("for-coaches" / "for-companies") for funnel attribution —
    # distinct from `segment` so a future page can map to an existing segment.
    source_page: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    __table_args__ = (
        CheckConstraint(
            "segment IN ('coach', 'company', 'contact', 'waitlist')",
            name="ck_access_requests_segment",
        ),
    )
