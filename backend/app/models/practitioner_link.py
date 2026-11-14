"""A human coach's link to one client (migrations 0203 + 0204).

Naming: in this codebase "coach" already means the AI coach (`coach_sessions`,
`coach_commitments`, `api/coach.py`). The human is a **practitioner** in code
and "your coach" in the UI.

The rule the table encodes: the coach is a guest in the client's workspace.
A link grants nothing until the client accepts it, grants only the scopes the
client switched on, and stops granting the moment the client revokes it.

Lifecycle
    invited   — the coach entered an email. `client_account_id` is NULL: the
                person may not have an account yet. Matched to an account by
                email once they sign in (the magic link is the mailbox proof).
    active    — the client accepted. `client_account_id` is set and the three
                `share_*` flags hold what they chose.
    declined  — the client said no. Terminal for this coach/email pair: a
                declined invitation cannot be re-sent.
    revoked   — either side ended it (`ended_by`). Share flags are cleared.
                The coach may invite again; it needs a fresh acceptance.

Scopes (all default false; the client picks):
    share_profile   — Career Base, roles, achievements.
    share_strategy  — Career Brief, positioning, master CVs.
    share_search    — pipeline, outcomes, tailored CVs and cover letters.

Never shareable through this table, by design: AI-coach transcripts and
memory, mood, reflections, raw personality answers, AI-coach commitments.
There is no column for them, so no flag can be flipped to expose them.
"""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

LINK_STATUSES = ("invited", "active", "declined", "revoked")
#: Scope name -> column. The single place a scope is turned into an attribute,
#: so a caller can never ask for an arbitrary column by string.
SCOPE_COLUMNS = {
    "profile": "share_profile",
    "strategy": "share_strategy",
    "search": "share_search",
}


class PractitionerLink(Base):
    __tablename__ = "practitioner_links"
    __table_args__ = (
        CheckConstraint(
            "status IN ('invited','active','declined','revoked')",
            name="ck_practitioner_links_status",
        ),
        CheckConstraint(
            "ended_by IS NULL OR ended_by IN ('client','practitioner')",
            name="ck_practitioner_links_ended_by",
        ),
        # An active link always knows which account it grants access to.
        CheckConstraint(
            "status <> 'active' OR client_account_id IS NOT NULL",
            name="ck_practitioner_links_active_has_client",
        ),
        # One row per coach/email pair: re-inviting reuses the row, which is
        # what makes "declined is terminal" enforceable.
        UniqueConstraint(
            "practitioner_account_id", "client_email",
            name="uq_practitioner_links_practitioner_email",
        ),
        Index("ix_practitioner_links_practitioner", "practitioner_account_id"),
        Index("ix_practitioner_links_client", "client_account_id"),
        # Serves "pending invitations for this email" on Home / Settings and
        # the signup-gate check in /auth/request.
        Index("ix_practitioner_links_email_status", "client_email", "status"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    # Both CASCADE: deleting either account removes the link (GDPR erasure
    # needs no extra step for linked rows; invited-by-email rows are purged
    # explicitly in the delete paths — see services/practice.purge_for_email).
    practitioner_account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    client_account_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=True,
    )
    # Lower-cased. The address the invitation was sent to; once the link is
    # active the account is the identity and this is only the roster label
    # for a client who has not accepted yet.
    client_email: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default="invited", server_default="invited"
    )
    share_profile: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    share_strategy: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    share_search: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    # Optional personal line from the coach, shown in the invitation. Plain
    # text; escaped wherever it is rendered.
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    ended_by: Mapped[str | None] = mapped_column(String(12), nullable=True)
    invited_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when the coach removes the row from their roster. The row is kept so
    # a declined invitation stays declined.
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # When the coach last opened this client — "what changed since" in the
    # before-session brief.
    last_viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
