import hashlib
import secrets
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="", server_default="")
    avatar: Mapped[str] = mapped_column(String(8), nullable=False, default="", server_default="")
    is_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    subscription_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="active", server_default="active"
    )
    intent_answer: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    intent_path: Mapped[str] = mapped_column(
        String(16), nullable=False, default="", server_default=""
    )
    interface_language: Mapped[str] = mapped_column(
        String(5), nullable=False, default="en", server_default="en"
    )
    cv_language: Mapped[str] = mapped_column(
        String(5), nullable=False, default="en", server_default="en"
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)


class MagicToken(Base):
    __tablename__ = "magic_tokens"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()
