"""Personal access tokens for the MCP server (migration 0289).

A token lets one outside client (Claude Desktop, Claude Code, an agent such as
Hermes, a scheduled routine) act for one account over MCP, within the scopes it
was given. Created in Settings -> Connected apps, shown once, revocable.

Only the SHA-256 of the token is stored, the same pattern as `magic_tokens`; a
leaked database row cannot be replayed. `token_prefix` is the first characters
of the raw token so the user can tell their tokens apart in the list.

OAuth 2.1 grants for claude.ai and ChatGPT come later (Phase 1b) in their own
tables; personal tokens stay for headless clients that cannot click through a
consent screen.

ON DELETE CASCADE: erasing the account erases its tokens. Revoked rows are
kept 90 days for the audit trail, then swept (services/retention.py).
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class MCPToken(Base):
    __tablename__ = "mcp_tokens"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    #: The user's label, e.g. "Hermes on my laptop".
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    token_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    #: Space-separated, OAuth style: "profile:read profile:write jobs:read jobs:write".
    scopes: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_mcp_tokens_revoked_after_created",
        ),
        Index("ix_mcp_tokens_account_created", "account_id", "created_at"),
    )

    @property
    def scope_set(self) -> frozenset[str]:
        return frozenset(self.scopes.split())
