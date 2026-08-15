import logging
import time
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool
from sqlalchemy.exc import OperationalError

from alembic import context
from app import models  # noqa: F401  ensure models are registered with Base.metadata
from app.config import settings
from app.db import Base

config = context.config
# Migrations run against the DIRECT (session-mode) URL, never a transaction
# pooler: DDL, advisory locks and multi-statement transactions need a real
# session. `db_direct_url` falls back to `db_url` on the NAS / local, where
# `db_url` is already a direct connection (A4, cloud migration).
config.set_main_option("sqlalchemy.url", settings.db_direct_url or settings.db_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _connect_with_retry(connectable, attempts: int = 10, delay: float = 2.0):
    """Connect, retrying on a not-yet-ready DB.

    On a FRESH Postgres volume the container runs initdb — during which it
    briefly accepts local connections (so the compose healthcheck's `pg_isready`
    goes green) and then RESTARTS to listen on TCP. A `migrate` container that
    connects in that window gets "connection refused" and, because it runs with
    `restart: "no"`, fails permanently (self-heals only on a later `up`).
    Retrying rides out the initdb -> TCP-restart gap; it also hardens cloud
    deploys against a briefly-unreachable managed DB.
    """
    log = logging.getLogger("alembic.env")
    for attempt in range(1, attempts + 1):
        try:
            return connectable.connect()
        except OperationalError:
            if attempt == attempts:
                raise
            log.warning(
                "DB not ready (attempt %d/%d) — retrying in %.0fs", attempt, attempts, delay
            )
            time.sleep(delay)


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with _connect_with_retry(connectable) as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
