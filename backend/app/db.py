from collections.abc import Iterator
from datetime import datetime

from sqlalchemy import DateTime, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import settings


def engine_kwargs(
    url: str,
    *,
    transaction_pooler: bool,
    pool_size: int,
    max_overflow: int,
) -> dict:
    """SQLAlchemy engine kwargs sized to how ``url`` actually reaches Postgres.

    Three shapes (A4, cloud migration):

    - **SQLite** (unit-test DB): SingletonThreadPool, which rejects pool-sizing
      kwargs — so pass none of them.
    - **Transaction pooler** (Render pooled URL / PgBouncer, ``transaction_pooler``):
      ``NullPool`` — the pooler owns the pooling, so a client-side QueuePool
      would stack a second layer and exhaust the pooler's own limits — plus
      psycopg3 ``prepare_threshold=None``, because a transaction pooler hands
      each checkout a different backend and cannot carry server-side prepared
      statements (the "prepared statement 's0' does not exist" class of errors).
    - **Direct Postgres** (NAS / local / a session-mode URL): a bounded
      QueuePool with recycle + timeout, exactly the pre-cloud NAS deploy.

    ``pool_pre_ping`` is set in every non-SQLite shape — it validates a
    connection on checkout (covers a Postgres restart or a pooler dropping an
    idle backend) and is compatible with both NullPool and QueuePool.
    """
    kwargs: dict = {"pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        # SQLite (SingletonThreadPool) takes no QueuePool sizing kwargs — but
        # pool_pre_ping is fine and matches the pre-A4 behaviour.
        return kwargs
    if transaction_pooler:
        kwargs["poolclass"] = NullPool
        # psycopg3 connect arg. Omittable on a direct connection, mandatory
        # behind a transaction pooler.
        kwargs["connect_args"] = {"prepare_threshold": None}
        return kwargs
    kwargs.update(
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_recycle=1800,
        pool_timeout=30,
    )
    return kwargs


engine = create_engine(
    settings.db_url,
    **engine_kwargs(
        settings.db_url,
        transaction_pooler=settings.db_transaction_pooler,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    ),
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


class Base(DeclarativeBase):
    # Every timestamp column in the schema is TIMESTAMPTZ (migrations have
    # always created them that way); a bare `Mapped[datetime]` would
    # otherwise map to naive DateTime() and drift from the database.
    type_annotation_map = {datetime: DateTime(timezone=True)}


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
