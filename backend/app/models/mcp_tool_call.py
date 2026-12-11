"""One row per MCP tool call (migration 0290).

Who called which tool, through which token, whether it worked and how long it
took. No arguments and no results are stored: the row is an audit and usage
signal, not a copy of the data. Feeds a later admin usage view and abuse
checks. CASCADE on the account, SET NULL on the token (a swept token keeps
its call history). Swept after 90 days (services/retention.py).
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class MCPToolCall(Base):
    __tablename__ = "mcp_tool_calls"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("mcp_tokens.id", ondelete="SET NULL"),
        nullable=True,
    )
    #: Set instead of token_id when the call came through an OAuth grant (0293).
    grant_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("oauth_grants.id", ondelete="SET NULL"),
        nullable=True,
    )
    tool: Mapped[str] = mapped_column(String(60), nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_mcp_tool_calls_account_created", "account_id", "created_at"),
        Index("ix_mcp_tool_calls_created", "created_at"),
    )
