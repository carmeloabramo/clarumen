"""Inbound segment lead (smoke-test for /for-coaches + /for-companies, migration 0176).

A visitor on a segment marketing page submits the "request access" form; we
persist the lead here (source of truth) and best-effort email the founder. The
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
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    # Which segment the lead came from. CHECK keeps it to the values we ship:
    # the two segment pages ('coach'/'company') plus the general contact form
    # ('contact', migration 0178).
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
            "segment IN ('coach', 'company', 'contact')",
            name="ck_access_requests_segment",
        ),
    )
