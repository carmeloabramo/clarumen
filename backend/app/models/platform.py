from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Integer,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class PlatformConfig(Base):
    """Single-row platform settings. Always upsert on id=1."""

    __tablename__ = "platform_config"
    __table_args__ = (
        CheckConstraint("signup_cap >= 0", name="ck_platform_config_signup_cap"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    # Friends-and-family signup gate (migration 0174). When TRUE, creating a
    # new account at /auth/request requires a valid invite code. Default FALSE
    # so dev/test and the pre-gate behaviour are unchanged until flipped.
    invites_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Invite-only beta (migration 0209): the most accounts that may ever
    # complete a first sign-in. 0 = no cap. Enforced in services/signup_cap.py.
    signup_cap: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Free-tier allowance overrides (migration 0209), e.g. {"jobs": 5}. NULL or
    # a missing key = the code default in services/quotas.py _FREE_LIMITS.
    free_limits: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    global_daily_budget_cents: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    account_daily_budget_cents: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    # Daily cap for free accounts (migration 0282). NULL = same as
    # account_daily_budget_cents, which then applies to every account.
    free_account_daily_budget_cents: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    # Monthly spend line for Health and the digest (0282). Alert only, never
    # enforced; 0 = none.
    global_monthly_budget_cents: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    # AI spend allowed per paid/comp account per 30-day period (0283), counted
    # from subscription_started_at (created_at when none). 0 = off.
    paid_monthly_allowance_cents: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    # Spend the weekly coach memory review may reach in any 7 days (0286).
    # 0 = off. See agents/memory_review.py.
    memory_review_weekly_cents: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    coach_max_chars_per_message: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="4000"
    )
    coach_max_turns_per_session: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="50"
    )
    # Playback mode (migration 0273): the career coach decides when to reflect
    # back directions and the synthesis runs without a click, in the chat.
    # Off = the click flow. See services/coach_playback.py.
    coach_auto_synthesis: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # MCP kill switch (migration 0288). Off = the MCP endpoint serves nobody,
    # whatever accounts.mcp_access says. Admin -> Settings.
    mcp_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Jobs an outside AI may add per user per day over MCP (migration 0291,
    # owner decision 2026-12-11). The website is not capped by this.
    mcp_daily_job_cap: Mapped[int] = mapped_column(
        Integer, nullable=False, default=15, server_default="15"
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
