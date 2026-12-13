from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, func
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ProfilePreference(Base):
    """A short constraint or preference about how Clarumen should work for
    this user: "won't relocate", "salary floor 70k", "British spelling"
    (migration 0227).

    Only `confirmed` rows are injected, through `agents._strategy_context`, so
    every agent that reads the strategy block respects them. `suggested` rows
    come from the nightly pass and wait for the user. `dismissed` rows are kept
    90 days so the same suggestion isn't made again, then swept.

    Never shared with practitioners: nothing in services/practice.py reads it.
    """

    __tablename__ = "profile_preferences"
    __table_args__ = (
        CheckConstraint(
            "status IN ('suggested','confirmed','dismissed')",
            name="profile_preferences_status_check",
        ),
        CheckConstraint(
            "origin IN ('user','nightly','coach','mcp')",
            name="profile_preferences_origin_check",
        ),
        Index("ix_profile_preferences_account_status", "account_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    origin: Mapped[str] = mapped_column(String(12), nullable=False)
    evidence: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=sa_text("'[]'::jsonb")
    )
    # Why it was suggested, in one line, for the review card.
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
    # When it was confirmed or dismissed.
    resolved_at: Mapped[datetime | None] = mapped_column(nullable=True)
