"""Admin Model lab comparison runs and test-suite batches (migrations 0210,
0212). See services/model_lab.py and services/model_lab_suite.py."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ModelLabBatch(Base):
    """One test-suite run: a set of built-in cases through up to 3 models, or
    (0271) through up to 5 maker lanes, each case on the lane's model for the
    case's size class."""

    __tablename__ = "model_lab_batches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'done', 'interrupted')", name="ck_model_lab_batches_status"
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Model ids, or for a makers batch the lane labels (result rows use the
    # label as their `model` key, so summaries and "best" picks work alike).
    models: Mapped[list] = mapped_column(JSONB, nullable=False)
    # Makers batches only (0271): [{label, small, medium, large}] and an
    # optional {prompt_kind: class} override for this batch.
    lanes: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    class_overrides: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    case_ids: Mapped[list] = mapped_column(JSONB, nullable=False)
    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    # running -> done; `interrupted` is set lazily when a running batch has
    # made no progress for a while (the API process restarted mid-run).
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ModelLabRun(Base):
    __tablename__ = "model_lab_runs"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    created_by: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
    prompt_kind: Mapped[str | None] = mapped_column(String(64), nullable=True)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    user_input: Mapped[str] = mapped_column(Text, nullable=False)
    # [{model, output, error, latency_ms, prompt_tokens, completion_tokens,
    #   cached_tokens, cost_usd, applies_as, checks?}] in the order the models
    #   were picked. `checks` ([{label, ok, detail}]) only on test-suite rows.
    #   Makers batches: `model` is the lane label, plus `model_id` (the
    #   OpenRouter id that ran), `size_class` and `stop_reason`.
    results: Mapped[list] = mapped_column(JSONB, nullable=False)
    # Test-suite rows only (0212): the batch and the fixture case they ran.
    batch_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("model_lab_batches.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    case_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # The model whose answer the admin picked as best for this case.
    preferred_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
