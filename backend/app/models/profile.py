from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Profile(Base):
    __tablename__ = "profiles"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    avatar: Mapped[str] = mapped_column(String(8), nullable=False, default="")
    llm_api_key_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    llm_provider: Mapped[str] = mapped_column(String(20), nullable=False, default="anthropic")
    llm_model: Mapped[str] = mapped_column(String(100), nullable=False, default="claude-opus-4-7")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    intent_answer: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    intent_path: Mapped[str] = mapped_column(String(16), nullable=False, default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
