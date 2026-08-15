"""Scheduled maintenance entrypoint (A7, cloud migration).

The daily time-based sweeps — auth-data retention (anonymise old auth_events,
delete long-revoked sessions) and rate-limit counter reaping — used to run only
on an in-process timer inside the worker. On the NAS/compose stack that is still
how they run (`settings.retention_in_worker=True`, no external scheduler). On
Render the worker is stripped to queue-drain + reaper and a **Render Cron Job**
runs `python -m app.cron` daily instead (`RETENTION_IN_WORKER=false`).

Both paths call `run_maintenance()` so the logic lives in exactly one place.
"""

from __future__ import annotations

import logging
import os

from app.db import SessionLocal
from app.services import rate_limit, retention

log = logging.getLogger(__name__)


def run_maintenance(db) -> None:
    """Daily idempotent sweeps. Safe from the worker loop or a standalone cron
    invocation. ``retention.sweep`` commits its own writes; the rate-limit reap
    is committed here."""
    counts = retention.sweep(db)
    deleted = rate_limit.sweep_expired(db)
    db.commit()
    log.info(
        "cron: retention swept %s; reaped %d expired rate-limit counters",
        counts,
        deleted,
    )


def main() -> None:
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    )
    db = SessionLocal()
    try:
        run_maintenance(db)
        log.info("cron: maintenance sweep complete")
    finally:
        db.close()


if __name__ == "__main__":
    main()
