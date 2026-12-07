"""Withdrawal declarations under art. 6:230oa BW.

A durable record of a consumer exercising the right of withdrawal through the
function the law requires us to provide on the online interface.

Why its own table rather than an existing one: `auth_events` and `events` are
both anonymised at 90 days by the retention sweep, and a withdrawal can be
disputed long after that. Evidence has to outlive the sweep.

`account_id` is SET NULL rather than CASCADE, and `account_email` is retained,
because a withdrawal is a record of a contractual act between two parties — it
must survive the consumer later erasing their account. That is a deliberate
residual identifier through Art. 17, on the same footing as
`api_write_flags.account_ref`, and it is recorded as such in `docs/22-ropa.md`
and `docs/25-dsar-procedure.md`.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class WithdrawalRequest(Base):
    __tablename__ = "withdrawal_requests"
    __table_args__ = (
        Index("ix_withdrawal_requests_account", "account_id"),
        Index("ix_withdrawal_requests_submitted", "submitted_at"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True
    )
    account_email: Mapped[str] = mapped_column(String(255), nullable=False)

    # art. 6:230oa(2)(a)-(c): the three things the function must let the consumer
    # give or confirm — their name, what contract they are withdrawing from, and
    # where we should send the confirmation.
    consumer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    plan_tier: Mapped[str] = mapped_column(String(16), nullable=False)
    contract_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    confirm_email: Mapped[str] = mapped_column(String(255), nullable=False)

    # Stored explicitly rather than leaning on `created_at`: art. 6:230oa(4)
    # requires the receipt to state the time of submission, and the value the
    # consumer is told must be the value we keep.
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    receipt_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    stripe_subscription_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set by hand today. The refund is due within 14 days, which is ample for a
    # founder-in-the-loop step at current volume, and moving money automatically
    # on a path this new is not a trade worth making yet.
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
