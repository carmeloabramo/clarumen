"""One row per off-platform backup attempt (migration 0194).

Exists so `/admin/health` can report backup *outcome* rather than backup
*configuration*. The credentials live on `clarumen-cron` alone and the health
endpoint is served by `clarumen-api`, so config is invisible across that
boundary — but the database is not.

Failures are recorded too. "The last attempt failed" and "there has been no
attempt for three days" are different incidents needing different responses,
and a success-only table cannot tell them apart.
"""
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Index,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class BackupRun(Base):
    __tablename__ = "backup_runs"
    __table_args__ = (
        Index("ix_backup_runs_ok_started", "started_at", postgresql_where=text("ok")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    object_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
