"""Auth-event audit table (Bucket A A5).

Append-only log of authentication-related actions: magic-link requests,
verify successes / failures, logouts, future key-decrypt + admin actions.

GDPR Art. 33 forensics primitive: when answering "what did the attacker
access during the breach window?", this is the table that produces the
account-level timeline. Pairs with structlog request-id correlation
(Bucket A A13) so individual log lines can be tied back to a single
request.

Rows never UPDATE'd. Retention policy is 90 days post-launch — anonymise
the account_id via FK SET NULL after that. Today, full rows are kept.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AuthEvent(Base):
    __tablename__ = "auth_events"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # SET NULL on account deletion so the audit trail survives Art. 17 erasure
    # in anonymised form. The retention policy zeroes account_id at 90 days
    # anyway; SET NULL just brings that forward when the user is the actor.
    account_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    ip: Mapped[str | None] = mapped_column(INET, nullable=True)
    ua: Mapped[str | None] = mapped_column(String(512), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_auth_events_account_created", "account_id", "created_at"),
        Index("ix_auth_events_event_created", "event_type", "created_at"),
    )
