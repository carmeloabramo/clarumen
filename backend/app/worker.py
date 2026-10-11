"""Assessment worker — claims queued assessments and executes them.

Stage 0 of the throughput design (decisions log 2026-06-06). Runs as
a separate container in the compose stack (same image as the API,
different command: `python -m app.worker`). The API process only
enqueues; this process owns execution, so an API deploy/restart never
drops in-flight assessment work.

Topology: `settings.assessment_worker_concurrency` threads, each an
independent claim→execute loop against its own DB session. Safe to
run N replicas of this container — FOR UPDATE SKIP LOCKED claiming
needs no coordination. A reaper thread re-queues expired leases every
60s (any worker may reap; it's idempotent).

Shutdown: SIGTERM/SIGINT set a stop event; loops exit after their
current job. A hard kill mid-job is also safe — the lease expires and
the reaper re-queues the row (attempts-capped).

Logging: plain stdlib logging, not the API's structlog pipeline —
importing app.main here would drag in the whole FastAPI app (and its
Sentry init) for a formatter. Revisit if worker logs need to land in
the same JSON ingestion as the API's.
"""
from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time

from sqlalchemy import text
from sqlalchemy.orm.exc import StaleDataError

from app.config import settings
from app.db import SessionLocal
from app.services import assessment_queue
from app.services.assessment_runner import run_to_terminal

log = logging.getLogger(__name__)

_REAP_INTERVAL_SECONDS = 60.0
_RETENTION_INTERVAL_SECONDS = 24 * 60 * 60  # daily
# Backup staleness. Checked every 6h against a 48h threshold, so the alert lands
# within a quarter-day of the window opening rather than up to a full day later.
# The cost of checking is two indexed queries, so frequency is close to free —
# the constraint is alert volume, and that is handled by the module's own 24h
# debounce rather than by checking rarely.
_BACKUP_CHECK_INTERVAL_SECONDS = 6 * 60 * 60

# Container liveness. The worker has no HTTP server, so the Docker
# healthcheck reads the mtime of this file. Process *exit* is already
# covered by `restart: unless-stopped`; this catches the "alive but
# fully wedged" case (every thread stopped scheduling). A single
# wedged work-loop among N is not detected here — that is bounded by
# the per-call LLM timeout, not by this heartbeat.
# NOTE: /tmp must be writable. If the container is ever run with a read-only
# root filesystem, mount /tmp as tmpfs or the heartbeat (and healthcheck) fail.
_HEARTBEAT_PATH = os.environ.get("WORKER_HEARTBEAT_PATH", "/tmp/worker.heartbeat")
_HEARTBEAT_INTERVAL_SECONDS = 15.0

_stop = threading.Event()

_LAST_RESORT_ERROR = "Unexpected error during assessment. Click Retry to try again."


def _job_gone(db, job_id) -> bool:
    return (
        db.execute(text("SELECT 1 FROM jobs WHERE id = :job_id"), {"job_id": str(job_id)}).first()
        is None
    )


def _fail_last_resort(db, item: assessment_queue.ClaimedItem) -> None:
    """Mark job + queue row failed after an unexpected error, so the
    row is not stranded at `running` until the lease expires."""
    try:
        db.execute(
            text(
                """
                UPDATE jobs
                SET assessment_status = 'failed', assessment_error = :err
                WHERE id = :job_id AND assessment_status = 'running'
                """
            ),
            {"job_id": str(item.job_id), "err": _LAST_RESORT_ERROR},
        )
        assessment_queue.finalize(db, item.queue_id, succeeded=False, error=_LAST_RESORT_ERROR)
        db.commit()
    except Exception:
        log.exception("worker: also failed to finalize job %s", item.job_id)
        db.rollback()


def _execute_claimed(db, item: assessment_queue.ClaimedItem) -> None:
    """Run one claimed item to a terminal state and commit job +
    queue writes in a single transaction."""
    try:
        ok, err = run_to_terminal(db, item.account_id, item.job_id)
        assessment_queue.finalize(db, item.queue_id, succeeded=ok, error=err)
        db.commit()
    except StaleDataError:
        # The job row vanished between run_to_terminal's load and this
        # commit — the LLM call leaves a 60-110s window for a user delete
        # or an account-erasure cascade. Expected race, not a worker
        # fault: the queue row went with it (ON DELETE CASCADE), so there
        # is nothing to finalize. Confirm the row is really gone before
        # downgrading; any other stale write stays an error.
        db.rollback()
        if _job_gone(db, item.job_id):
            log.warning("worker: job %s deleted mid-assessment; result discarded", item.job_id)
            db.rollback()
            return
        log.exception("worker: unexpected error executing job %s", item.job_id)
        _fail_last_resort(db, item)
    except Exception:
        # Last-resort guard: run_to_terminal is designed not to raise,
        # but a connection drop or a bug must not kill the loop nor
        # strand the row at `running` until the lease expires.
        log.exception("worker: unexpected error executing job %s", item.job_id)
        db.rollback()
        _fail_last_resort(db, item)


def _work_loop(worker_id: str) -> None:
    log.info("worker loop %s started", worker_id)
    while not _stop.is_set():
        db = SessionLocal()
        try:
            item = assessment_queue.claim(db, worker_id)
            if item is None:
                # Empty backlog or caps reached — idle-poll. The claim
                # probe is index-only (ix_aq_claimable), so this is
                # effectively free.
                _stop.wait(settings.assessment_poll_seconds)
                continue
            log.info(
                "worker %s claimed job %s (attempt %d)",
                worker_id,
                item.job_id,
                item.attempts,
            )
            _execute_claimed(db, item)
        except Exception:
            # Claim-path failure (e.g. DB hiccup): log, breathe, retry.
            log.exception("worker %s: claim cycle failed", worker_id)
            _stop.wait(settings.assessment_poll_seconds)
        finally:
            db.close()
    log.info("worker loop %s stopped", worker_id)


def _retention_loop() -> None:
    """Daily in-process maintenance sweep (auth-data retention + rate-limit
    counter reaping). Idempotent; runs once on startup then every 24h.

    Only started when `settings.retention_in_worker` is true (the NAS/compose
    stack). On Render this loop is disabled and a Render Cron Job runs
    `python -m app.cron` instead — the same `run_maintenance` body (A7)."""
    from app.cron import run_maintenance

    while not _stop.is_set():
        db = SessionLocal()
        try:
            run_maintenance(db)
        except Exception:
            log.exception("worker: maintenance sweep failed")
        finally:
            db.close()
        _stop.wait(_RETENTION_INTERVAL_SECONDS)


def _backup_staleness_loop() -> None:
    """Alert when no backup has succeeded for too long.

    Lives here rather than in the cron for an unavoidable reason: **the cron
    cannot check itself**. A cron that stops being invoked never fails, so it is
    never running to notice, and no failure-shaped detector — ours or Render's —
    can see it. A different process has to look.

    Runs regardless of `retention_in_worker`. That flag decides where the
    *maintenance sweep* belongs; this is a monitor, and the process it monitors
    is a different one on every deployment shape.

    First check is deferred by one interval. On a cold start the worker and the
    cron come up together, and a worker that alerts before the cron has had a
    chance to run would be reporting its own startup as an outage.
    """
    from app.services import backup_monitor

    last_alert = None
    _stop.wait(_BACKUP_CHECK_INTERVAL_SECONDS)
    while not _stop.is_set():
        db = SessionLocal()
        try:
            last_alert = backup_monitor.check_and_alert(db, last_alert_at=last_alert)
        except Exception:
            # backup_monitor swallows its own errors; this is the backstop that
            # keeps a monitoring sidecar from ever killing the worker thread.
            log.exception("worker: backup staleness check raised")
        finally:
            db.close()
        _stop.wait(_BACKUP_CHECK_INTERVAL_SECONDS)


def _heartbeat_loop() -> None:
    """Touch the heartbeat file every interval so the container
    healthcheck can tell a live process from a deadlocked one."""
    while not _stop.is_set():
        try:
            with open(_HEARTBEAT_PATH, "w") as fh:
                fh.write(str(time.time()))
        except OSError:
            log.exception("worker: failed to write heartbeat file")
        _stop.wait(_HEARTBEAT_INTERVAL_SECONDS)


def _reaper_loop() -> None:
    while not _stop.is_set():
        db = SessionLocal()
        try:
            assessment_queue.reap_expired(db)
        except Exception:
            log.exception("worker: reaper cycle failed")
        finally:
            db.close()
        _stop.wait(_REAP_INTERVAL_SECONDS)


def main() -> None:
    logging.basicConfig(
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    )
    # After basicConfig, never before: LoggingIntegration attaches a root handler
    # and basicConfig is a no-op once handlers exist. Every `log.exception` in the
    # loops below becomes a Sentry event from here on — until 2026-08-22 they went
    # nowhere but Render's log stream. Import is local to keep module import cheap.
    from app.observability import init_sentry

    if init_sentry("worker"):
        log.info("Sentry initialised")

    def _handle_stop(signum: int, _frame: object) -> None:
        log.info("worker: received signal %d, draining", signum)
        _stop.set()

    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    base = f"{socket.gethostname()}:{os.getpid()}"
    threads = [
        threading.Thread(target=_work_loop, args=(f"{base}#{i}",), name=f"work-{i}")
        for i in range(settings.assessment_worker_concurrency)
    ]
    threads.append(threading.Thread(target=_reaper_loop, name="reaper"))
    # On Render, retention runs from a separate cron job (python -m app.cron),
    # so the worker skips the in-process loop (RETENTION_IN_WORKER=false).
    if settings.retention_in_worker:
        threads.append(threading.Thread(target=_retention_loop, name="retention"))
    threads.append(threading.Thread(target=_heartbeat_loop, name="heartbeat"))
    # Not gated on retention_in_worker: that flag chooses where the maintenance
    # sweep runs, whereas this watches a cron in another process entirely.
    threads.append(threading.Thread(target=_backup_staleness_loop, name="backup-staleness"))
    for t in threads:
        t.start()
    log.info(
        "assessment worker up: %d loop(s), global cap %d, lease %ds",
        settings.assessment_worker_concurrency,
        settings.assessment_global_concurrency,
        settings.assessment_lease_seconds,
    )
    for t in threads:
        t.join()
    log.info("assessment worker shut down cleanly")


if __name__ == "__main__":
    main()
