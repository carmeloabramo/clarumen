from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AgentRefusal(Base):
    __tablename__ = "agent_refusals"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent: Mapped[str] = mapped_column(Text, nullable=False)
    # NOTE: rows written from 2026-05-16 onward (commit 963f5f0) are HTML-
    # escaped at write time in `services/agent_refusals.log_refusal`. Rows
    # written before that date are raw user input and may contain HTML or
    # markdown tokens. Any admin viewer that renders this column as HTML/
    # markdown must either (a) gate on `created_at >= '2026-05-16'` and
    # render legacy rows as plain text, or (b) re-escape at render time.
    raw_input: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    classifier_response: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Off-topic refusals capture the coach's preceding turn so a "safe" label
    # is eval-ready (the topic-classifier eval format is (prior, user, expected)).
    # HTML-escaped at write time like raw_input. NULL for non-coach refusals
    # and for rows written before migration 0171. (migration 0171)
    prior_assistant_turn: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Future "review session" linkage. SET NULL so the refusal survives the
    # session being deleted. NULL for non-coach refusals + pre-0171 rows.
    coach_session_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("coach_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
