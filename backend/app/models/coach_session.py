from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class CoachSession(Base):
    __tablename__ = "coach_sessions"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    messages: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    phase: Mapped[str] = mapped_column(Text, nullable=False, default="chat")
    focus_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    synthesis: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    # Discriminates the synthesis JSONB shape so the frontend dispatches
    # cleanly without sniffing the JSON. 'directions' = the original
    # find-a-direction synthesis (cv_md/achievements_md/positioning_md);
    # 'offer_decision' = Phase 1 multi-offer support; 'promotion' = the
    # queued Phase 2. NULL until synthesis runs at least once.
    synthesis_kind: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open")
    context: Mapped[str] = mapped_column(
        String(40), nullable=False, default="coach", server_default="coach"
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
