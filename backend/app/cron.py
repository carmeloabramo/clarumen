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
from datetime import UTC, datetime

from app.db import SessionLocal
from app.services import backup, billing, rate_limit, retention

log = logging.getLogger(__name__)


def run_maintenance(db) -> dict[str, str]:
    """Daily idempotent sweeps. Safe from the worker loop or a standalone cron
    invocation. ``retention.sweep`` commits its own writes; the rate-limit reap
    is committed here."""
    counts = retention.sweep(db)
    deleted = rate_limit.sweep_expired(db)
    # Stripe abandons webhook retries after roughly three days, so a month-old
    # idempotency row can never be consulted again. Reaped here purely to stop a
    # table nobody reads from growing without bound.
    stale_events = billing.sweep_old_events(db)
    db.commit()
    log.info(
        "cron: retention swept %s; reaped %d expired rate-limit counters, "
        "%d old stripe events",
        counts,
        deleted,
        stale_events,
    )
    # Step outcomes feed the nightly ops digest (main() below). The sweeps
    # above raise on failure, so reaching here means they succeeded.
    return {
        "sweeps": "ok",
        "close_idle_sessions": run_close_idle_sessions_step(db),
        "memory_fold": run_memory_fold_step(db),
        "profile_consolidation": run_profile_consolidation_step(db),
        "memory_review": run_memory_review_step(db),
    }


def run_close_idle_sessions_step(db) -> str:
    """Close coach sessions idle for a week, so every coach surface opens a
    fresh thread instead of a stale one, and save each recent one's closing
    commitment (one small LLM call each, capped). The memory fold step below
    still folds them. Fenced so a failure never costs the other steps."""
    from app.services.coach_idle import capture_idle_commitments, close_idle_sessions

    try:
        closed = close_idle_sessions(db)
        counts = capture_idle_commitments(db, closed)
        log.info("cron: closed %d idle coach session(s); commitments %s", len(closed), counts)
        return "ok"
    except Exception:
        db.rollback()
        log.error("cron: closing idle coach sessions failed", exc_info=True)
        return "failed"


def run_memory_fold_step(db) -> str:
    """Fold idle, unclosed and previously-failed coach sessions into coach
    memory (migration 0224). LLM calls, so last and fenced: a provider outage
    must never cost the sweeps above, and those have already committed."""
    from app.agents.coach_memory import fold_pending_sessions

    try:
        folds = fold_pending_sessions(db)
        log.info("cron: coach memory fold sweep %s", folds)
        return "ok"
    except Exception:
        db.rollback()
        log.error("cron: coach memory fold sweep failed", exc_info=True)
        return "failed"


def run_profile_consolidation_step(db) -> str:
    """Nightly cross-tab learning pass (migration 0228): fold each account's
    pending profile signals into core memory and preference suggestions. LLM
    calls, so fenced like the fold step, and run after it so tonight's folded
    sessions are already in core memory when this reads it."""
    from app.agents.profile_consolidator import consolidate_pending_accounts

    try:
        result = consolidate_pending_accounts(db)
        log.info("cron: profile consolidation %s", result)
        return "ok"
    except Exception:
        db.rollback()
        log.error("cron: profile consolidation failed", exc_info=True)
        return "failed"


def run_memory_review_step(db) -> str:
    """Weekly review of each account's coach memory (migration 0286), spread
    over the nights. Last of the LLM steps so it reads tonight's folds and
    consolidation. Returns "off" when the weekly limit is 0, else the counts,
    which the digest prints as they are. Fenced like the other LLM steps."""
    from app.agents.memory_review import review_due_accounts

    try:
        totals = review_due_accounts(db)
        if totals is None:
            return "off"
        log.info("cron: memory review %s", totals)
        return (
            f"ok ({totals['reviewed']} reviewed, {totals['removed']} removed, "
            f"{totals['replaced']} corrected"
            + (", weekly limit reached" if totals["stopped_at_limit"] else "")
            + (f", {totals['failed']} failed" if totals["failed"] else "")
            + ")"
        )
    except Exception:
        db.rollback()
        log.error("cron: memory review failed", exc_info=True)
        return "failed"


def _record_run(
    started,
    *,
    ok: bool,
    object_key: str | None = None,
    size_bytes: int | None = None,
    error: str | None = None,
) -> None:
    """Persist the attempt so `/admin/health` can report it.

    Its own session and its own try/except: this is bookkeeping about a backup,
    and failing to write it must never turn a SUCCESSFUL backup into a reported
    failure. Worst case we lose one row and the health page shows a staler
    timestamp than reality — strictly better than the inverse.
    """
    from app.models.backup_run import BackupRun

    db = SessionLocal()
    try:
        db.add(
            BackupRun(
                started_at=started,
                finished_at=datetime.now(UTC),
                ok=ok,
                object_key=object_key,
                size_bytes=size_bytes,
                error=error,
            )
        )
        db.commit()
    except Exception:
        log.warning("cron: could not record the backup run", exc_info=True)
    finally:
        db.close()


def run_backup_step() -> str:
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
    started = datetime.now(UTC)
    try:
        result = backup.run_backup(db_url=os.environ.get("DB_URL", ""))
        if result is None:
            # Not configured yet. Deliberately NOT recorded: a row would make
            # "no backup configured" indistinguishable from "backup attempted",
            # and /admin/health would report a recent run that produced nothing.
            return "not configured"
        key, size = result
        log.info("cron: backup complete (%s)", key)
        _record_run(started, ok=True, object_key=key, size_bytes=size)
        return "ok"
    except Exception as exc:
        # Broad by intent: any failure to produce an off-platform copy is worth
        # a page, and the cron must still exit 0 for the sweeps that already ran.
        log.error("cron: BACKUP FAILED — %s", exc, exc_info=True)
        # Record the failure BEFORE attempting the page. If Resend is also down,
        # the durable record must survive — that is the whole reason /admin/health
        # reads the database rather than trusting a notification to have arrived.
        _record_run(started, ok=False, error=str(exc)[:2000])
        try:
            from app.services import mailer

            mailer.send_backup_failure_alert(error=str(exc))
        except Exception:
            log.error("cron: backup failed AND the page could not be sent", exc_info=True)
        return "failed"


def main() -> None:
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    )
    # After basicConfig, never before — see the same note in worker.py. This is
    # what makes the `log.error(..., exc_info=True)` in run_backup_step() reach
    # someone: a cron job that dies at 03:00 otherwise tells nobody.
    from app.observability import init_sentry

    if init_sentry("cron"):
        log.info("Sentry initialised")

    steps: dict[str, str] = {}
    db = SessionLocal()
    try:
        steps.update(run_maintenance(db))
        log.info("cron: maintenance sweep complete")
    except Exception:
        # A sweep failure must not stop the backup below (see
        # run_backup_step). Logged at error level so Sentry still pages.
        db.rollback()
        log.error("cron: maintenance sweep failed", exc_info=True)
        steps["sweeps"] = "failed"
    finally:
        db.close()

    # After the DB session is closed: the backup shells out to pg_dump with its
    # own connection and has no business holding an idle ORM session open across
    # a multi-second subprocess.
    steps["backup"] = run_backup_step()
    run_digest_step(steps)


def run_digest_step(steps: dict[str, str]) -> None:
    """Email the nightly ops digest. Last, so it reports every step above,
    and fenced: a digest failure is logged and never fails the cron run."""
    from app.services import ops_digest

    db = SessionLocal()
    try:
        ops_digest.send(db, steps)
    except Exception:
        log.error("cron: ops digest failed", exc_info=True)
    finally:
        db.close()


if __name__ == "__main__":
    main()
