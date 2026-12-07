from sqlalchemy import (
    BigInteger,
    Index,
    Integer,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class RateLimitCounter(Base):
    """Fixed-window rate-limit counter, shared across web + worker processes.

    Replaces the per-process in-memory deques in ``services/rate_limit.py`` so a
    cap holds across every process pointed at this Postgres (A5, cloud
    migration). Previously N workers each granted the full quota independently.

    One row per ``(scope, key, window)``. The atomic upsert in
    ``services/rate_limit.py`` increments ``count`` and reads it back in a
    single statement, so concurrent processes serialise on the row and never
    double-count. Stale rows are swept by the daily retention job
    (``rate_limit.sweep_expired``).
    """

    __tablename__ = "rate_limit_counters"
    __table_args__ = (
        Index("ix_rate_limit_counters_window_start", "window_start"),
    )

    # (scope, key) namespaces a bucket — e.g. ("llm_calls", "<account_id>") or
    # ("auth_ip", "1.2.3.4"). window_start is the epoch-second start of the
    # fixed window the request fell in: floor(now / window) * window. A given
    # (scope, key) always uses the same window length, so successive windows
    # occupy distinct rows.
    scope: Mapped[str] = mapped_column(Text, primary_key=True)
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    window_start: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
