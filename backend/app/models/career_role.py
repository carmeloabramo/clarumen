from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY as PG_ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class CareerRole(Base):
    __tablename__ = "career_roles"
    __table_args__ = (
        Index("ix_career_roles_account_start", "account_id", "start_date"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    company: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # Nullable since 0220: an import with no date leaves it empty for the user
    # to fill in, instead of the extractor inventing January 1.
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    employment_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_bullets: Mapped[list[str]] = mapped_column(
        PG_ARRAY(String), nullable=False, server_default="{}"
    )
    # The Phase A stop-gap `achievements` JSONB column was dropped in 0037.
    # Achievements linked to a role now live in the Achievement model
    # (Phase C) with role_id = this_role.id; query via
    # select(Achievement).where(role_id=...) rather than off the role row.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    # Bumped explicitly by the role API handlers (update_role,
    # regenerate_role_bullets) when the user manually edits a role. Read by
    # the coach_extractor to demote Refine/Remove proposals on recently-
    # edited fields to soft suggestions (1h cooldown). Distinct from
    # `updated_at`, which fires on any write — including extractor-applied
    # proposals — and would defeat the cooldown purpose.
    user_edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
