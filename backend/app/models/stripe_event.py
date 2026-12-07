"""Idempotency ledger for Stripe webhooks (migration 0198).

Stripe retries a webhook until it gets a 2xx, on its own schedule, across
network blips and deploys. A handler that is not idempotent double-applies: the
same `invoice.payment_failed` seen twice sends two dunning emails, and any
future handler that increments something would be plainly wrong.

The dedup is the table, not the handler. The event id goes in with
`ON CONFLICT DO NOTHING`; if the insert matched no rows, the event was already
handled and the request returns 200 having done nothing else. One atomic
statement, no read-then-write race — the same shape as `rate_limit_counters`
(`services/rate_limit.py:44-52`), the closest existing precedent.

**The insert and the handling share one transaction, and that is the whole
design.** Marking an event seen and then acting on it are not two steps that may
diverge:

- Insert first, handle, commit separately → handling fails, the row survives,
  Stripe retries, we skip it as a duplicate, and the event is **lost silently**.
  That is the failure mode this table would otherwise create rather than prevent.
- Handle first, insert after → a crash in between double-applies on retry.

Both in one transaction means a failure rolls the marker back with the work, so
Stripe's retry finds no row and processes it properly. There is deliberately no
`error` column: a failed event leaves nothing behind here, because leaving
something behind is exactly what would suppress the retry. Failures surface
through Sentry and the founder alert instead.

Append-only, reaped by `cron.run_maintenance` after the retention window —
Stripe stops retrying long before that, so an older row can never be needed.
"""
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Index,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class StripeEvent(Base):
    __tablename__ = "stripe_events"
    __table_args__ = (
        Index("ix_stripe_events_received_at", "received_at"),
    )

    #: Stripe's own event id (`evt_...`) as the primary key, because the dedup
    #: IS the identity. A surrogate key plus a unique index would express the
    #: same constraint less directly, and would permit a row without one.
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    #: `checkout.session.completed`, `invoice.payment_failed`, … Kept so a
    #: replay can be debugged, and so "what did Stripe actually send us" is
    #: answerable without opening their dashboard.
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
