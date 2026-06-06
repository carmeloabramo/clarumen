from datetime import datetime

from sqlalchemy import Integer, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class PlatformConfig(Base):
    """Single-row platform settings. Always upsert on id=1."""

    __tablename__ = "platform_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    global_daily_budget_cents: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    account_daily_budget_cents: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    coach_max_chars_per_message: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="4000"
    )
    coach_max_turns_per_session: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="50"
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
