from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

# Explicit pool bounds for the single-box NAS deploy. The api and one or
# more worker containers all point at the same Postgres, so unbounded
# per-process pools can drift toward Postgres's default max_connections=100.
# pool_recycle drops idle connections so a Postgres restart doesn't leave
# stale ones around. pool_pre_ping covers the gap between recycles.
# NOTE: do NOT switch to NullPool here — that advice in the cloud checklist
# is for PgBouncer (out of scope on the NAS) and would reconnect per checkout.
_engine_kwargs: dict = {"pool_pre_ping": True, "future": True}
if not settings.db_url.startswith("sqlite"):
    # QueuePool sizing applies to Postgres only. SQLite (the unit-test DB)
    # uses SingletonThreadPool, which rejects these kwargs.
    _engine_kwargs.update(
        pool_size=5,
        max_overflow=5,
        pool_recycle=1800,
        pool_timeout=30,
    )
engine = create_engine(settings.db_url, **_engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
