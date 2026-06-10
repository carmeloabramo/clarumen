from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Achievement(Base):
    __tablename__ = "achievements"
    # Declaration-only: both indexes exist in the DB since migration 0034.
    # Keeping them out of the ORM metadata would make a future
    # autogenerate propose dropping them.
    __table_args__ = (
        Index("ix_achievements_account_created", "account_id", "created_at"),
        Index("ix_achievements_role", "role_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Optional link to the role this achievement happened in. SET NULL on
    # delete so an achievement survives a role being deleted — the user can
    # re-link it via the modal. CASCADE would silently lose CV-tailoring
    # evidence the user worked to articulate.
    role_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("career_roles.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    metric: Mapped[str | None] = mapped_column(Text, nullable=True)
    skills: Mapped[list[str]] = mapped_column(
        ARRAY(String), nullable=False, default=list, server_default="{}"
    )
    # Set when the user explicitly marks a number-less achievement as
    # "not applicable" (a genuinely qualitative achievement — golden-rule 4).
    # Suppresses the `needs_metric` nudge so the gap UI doesn't nag forever.
    # NULL = never dismissed; a null `metric` with a null dismissal is what
    # `AchievementOut.needs_metric` flags. Added in 0114.
    metric_dismissed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    # Bumped explicitly by the achievement API handlers (create / update /
    # delete) when the user manually edits a row. Read by the
    # coach_extractor to demote Refine/Remove proposals on recently-
    # edited achievements to soft suggestions (1h cooldown). Distinct
    # from `updated_at`, which fires on any write — including extractor-
    # applied proposals — and would defeat the cooldown purpose.
    user_edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def needs_metric(self) -> bool:
        """True when this achievement has no quantified impact and the gap has
        not been dismissed. Drives the "Add a number" nudge in the UI. Read by
        AchievementOut via Pydantic's from_attributes."""
        return not (self.metric or "").strip() and self.metric_dismissed_at is None
