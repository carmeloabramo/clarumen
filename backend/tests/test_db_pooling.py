"""Tests for app.db.engine_kwargs — the deployment-aware pool selection (A4).

The same code runs on three connection topologies and must pick a different
pool each time:
  - SQLite (unit tests) — no QueuePool sizing kwargs.
  - A direct Postgres connection (NAS / local) — a bounded QueuePool.
  - A transaction-mode pooler (Render pooled URL / PgBouncer) — NullPool +
    psycopg3 prepared statements disabled.

Getting this wrong is a production outage, not a test-only nicety: a client-side
QueuePool stacked on top of a transaction pooler exhausts the pooler's limits,
and leaving prepared statements on behind a transaction pooler throws
"prepared statement does not exist" under load.
"""

from __future__ import annotations

from sqlalchemy.pool import NullPool

from app.db import engine_kwargs

_PG = "postgresql+psycopg://u:p@host:5432/db"


def test_sqlite_takes_no_pool_sizing_kwargs() -> None:
    kw = engine_kwargs(
        "sqlite:///:memory:", transaction_pooler=False, pool_size=5, max_overflow=5
    )
    assert kw["pool_pre_ping"] is True
    assert "poolclass" not in kw
    assert "connect_args" not in kw
    assert "pool_size" not in kw


def test_direct_postgres_uses_bounded_queuepool() -> None:
    kw = engine_kwargs(_PG, transaction_pooler=False, pool_size=7, max_overflow=3)
    assert kw["pool_size"] == 7
    assert kw["max_overflow"] == 3
    assert kw["pool_recycle"] == 1800
    assert kw["pool_timeout"] == 30
    # A direct connection is not behind a pooler: default QueuePool, prepared
    # statements left on.
    assert "poolclass" not in kw
    assert "connect_args" not in kw


def test_transaction_pooler_uses_nullpool_and_disables_prepared_statements() -> None:
    kw = engine_kwargs(_PG, transaction_pooler=True, pool_size=5, max_overflow=5)
    assert kw["poolclass"] is NullPool
    assert kw["connect_args"] == {"prepare_threshold": None}
    # No client-side pool sizing behind the pooler — it does the pooling.
    assert "pool_size" not in kw
    assert "max_overflow" not in kw


def test_pooling_defaults_are_direct_connection() -> None:
    """The defaults must describe a direct connection so the NAS / local /
    CI path keeps its bounded QueuePool. A silent flip of either default
    would push those environments onto the pooler code path."""
    from app.config import settings

    assert settings.db_transaction_pooler is False
    assert settings.db_direct_url is None
