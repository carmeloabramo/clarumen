"""Product-analytics event row.

Schema-mirrored to PostHog's event shape so a future migration is mechanical
(see migration 0029_analytics_events.py for the field-by-field rationale).
One row per discrete user action — instrumented at backend API choke points
via ``app.services.analytics.track()``.
"""
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_account_created", "account_id", "created_at"),
        Index("ix_events_created_at", "created_at"),
        Index("ix_events_distinct_created", "distinct_id", "created_at"),
        Index("ix_events_event_created", "event", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # Nullable until v1.1 anonymous tracking lands. For authenticated events
    # today, populate with `str(account_id)` so the cookie-id from a future
    # anonymous session can be merged in by an `identified` event linking the
    # two distinct_ids. Length matches the widened migration 0030 — 255 chars
    # leaves room for future namespacing schemes beyond a bare UUID.
    distinct_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    account_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    # 255 matches PostHog's event-name column width — leaves room for a
    # namespaced taxonomy (e.g. "job.application.status_changed") later.
    event: Mapped[str] = mapped_column(String(255), nullable=False)
    properties: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict
    )
    # Explicit tz=True so the ORM type matches migration 0029's column type
    # and naive vs aware datetime confusion is impossible at the boundary.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
