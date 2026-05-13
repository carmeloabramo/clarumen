"""Product-analytics event row.

Schema-mirrored to PostHog's event shape so a future migration is mechanical
(see migration 0029_analytics_events.py for the field-by-field rationale).
One row per discrete user action — instrumented at backend API choke points
via ``app.services.analytics.track()``.
"""
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Event(Base):
    __tablename__ = "events"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # Nullable until v1.1 anonymous tracking lands. For authenticated events
    # today, populate with `str(account_id)` so the cookie-id from a future
    # anonymous session can be merged in by an `identified` event linking the
    # two distinct_ids.
    distinct_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    account_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    profile_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    event: Mapped[str] = mapped_column(String(64), nullable=False)
    properties: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
