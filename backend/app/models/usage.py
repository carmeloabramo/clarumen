from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    cast,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class LLMUsage(Base):
    __tablename__ = "llm_usage"
    __table_args__ = (
        # Per-account budget check on every LLM call and the spend-anomaly
        # sweep filter on (account_id, created_at) — migration 0284.
        Index("ix_llm_usage_account_created", "account_id", "created_at"),
        Index("ix_llm_usage_agent", "agent", "created_at"),
        Index("ix_llm_usage_created", "created_at"),
        CheckConstraint(
            "cost_usd_micros IS NULL OR cost_usd_micros >= 0",
            name="ck_llm_usage_cost_usd_micros_nonneg",
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False
    )
    agent: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    # Cached prompt segments are billed separately and reported separately by
    # the API: `input_tokens` covers only the UNCACHED portion. Kept as two
    # columns because the rates differ (1.25x write, 0.1x read) and because
    # exact token counts make cost recomputable after a rate correction —
    # `cost_cents` is frozen at write time and the 2026-06-21 fix never
    # backfilled it. Migration 0195.
    cache_creation_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0
    )
    cache_read_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0
    )
    cost_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    # The charge the provider itself reported, in millionths of a USD. Set for
    # OpenRouter calls (every response carries `usage.cost`), NULL for the
    # direct API and Bedrock, which report tokens only. When set, `cost_cents`
    # is derived from it, so budgets see real spend for any vendor instead of
    # the static Claude price table. Migration 0270.
    cost_usd_micros: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # Which prompt the call ran: `agent` is a logging name and differs from
    # the kind on coach / assessor / synthesis paths. Set by call() and
    # call_stream() when the caller passes prompt_kind; NULL otherwise and
    # for rows before migration 0287. Ties cost and failure-rate changes to
    # prompt bumps.
    prompt_kind: Mapped[str | None] = mapped_column(String(40), nullable=True)
    prompt_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)


def spent_cents():
    """Per-row spend in cents for SUM() in budget gates: the exact provider
    charge when reported (`cost_usd_micros`, OpenRouter), else `cost_cents`.

    Identical to summing `cost_cents` while every row is Bedrock (micros
    NULL). On OpenRouter it stops sub-cent calls — most classifier calls —
    from counting as 0, which `round(cost * 100)` in cost_cents would do.
    Fractional, so compare with >= against the integer caps.
    """
    return func.coalesce(LLMUsage.cost_usd_micros / 10000.0, LLMUsage.cost_cents)


def sum_spent_cents():
    """SUM of `spent_cents()` rounded to whole cents as an INTEGER, for the
    admin spend views (their response fields are ints). NULL over no rows,
    like SUM itself, so callers keep their `coalesce(..., 0)`."""
    return cast(func.round(func.sum(spent_cents())), Integer)
