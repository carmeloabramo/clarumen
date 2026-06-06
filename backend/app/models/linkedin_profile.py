from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class LinkedInProfile(Base):
    __tablename__ = "linkedin_profiles"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    # Field widths match LinkedIn's documented profile limits as of 2026.
    headline: Mapped[str] = mapped_column(
        String(220), nullable=False, default="", server_default=""
    )
    about: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Ordered list; LinkedIn surfaces the top 3 prominently. Store all the
    # user wants to track, the UI controls display ordering.
    top_skills: Mapped[list[str]] = mapped_column(
        ARRAY(String), nullable=False, default=list, server_default="{}"
    )
    # Free-text markdown for the "Featured" section — links, accolades, etc.
    # The one place inside the LinkedIn profile where structured fields
    # don't fit the content shape (a Featured item is too heterogeneous).
    featured_md: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
