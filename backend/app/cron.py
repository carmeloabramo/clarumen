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
from app.services import backup, rate_limit, retention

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


def run_backup_step() -> None:
    """Daily off-platform database backup.

    Deliberately OUTSIDE `run_maintenance`, and with its own error handling.
    Two independent reasons:

    1. `run_maintenance` runs on the NAS/worker path too
       (`settings.retention_in_worker=True`), where no backup credentials exist
       and a backup makes no sense. Keeping it separate means that path is
       unchanged.
    2. A backup failure must not stop the retention sweep, and a sweep failure
       must not stop the backup. Bundling them makes the whole cron as fragile
       as its most fragile step.

    **Failure pages the founder.** A backup that stops running silently is
    indistinguishable from one that never existed, and both look fine until the
    day you need a restore. Render's cron-failure notification would also fire —
    if it is configured, which is a workspace default nobody has verified — so
    this does not depend on it.
    """
    try:
        key = backup.run_backup(db_url=os.environ.get("DB_URL", ""))
        if key:
            log.info("cron: backup complete (%s)", key)
    except Exception as exc:
        # Broad by intent: any failure to produce an off-platform copy is worth
        # a page, and the cron must still exit 0 for the sweeps that already ran.
        log.error("cron: BACKUP FAILED — %s", exc, exc_info=True)
        try:
            from app.services import mailer

            mailer.send_backup_failure_alert(error=str(exc))
        except Exception:
            log.error("cron: backup failed AND the page could not be sent", exc_info=True)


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

    # After the DB session is closed: the backup shells out to pg_dump with its
    # own connection and has no business holding an idle ORM session open across
    # a multi-second subprocess.
    run_backup_step()


if __name__ == "__main__":
    main()
