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

from sqlalchemy import text

from app.config import settings
from app.db import SessionLocal
from app.services import assessment_queue
from app.services.assessment_runner import run_to_terminal

log = logging.getLogger(__name__)

_REAP_INTERVAL_SECONDS = 60.0

_stop = threading.Event()

_LAST_RESORT_ERROR = "Unexpected error during assessment. Click Retry to try again."


def _execute_claimed(db, item: assessment_queue.ClaimedItem) -> None:
    """Run one claimed item to a terminal state and commit job +
    queue writes in a single transaction."""
    try:
        ok, err = run_to_terminal(db, item.account_id, item.job_id)
        assessment_queue.finalize(db, item.queue_id, succeeded=ok, error=err)
        db.commit()
    except Exception:
        # Last-resort guard: run_to_terminal is designed not to raise,
        # but a connection drop or a bug must not kill the loop nor
        # strand the row at `running` until the lease expires.
        log.exception("worker: unexpected error executing job %s", item.job_id)
        db.rollback()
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
            assessment_queue.finalize(
                db, item.queue_id, succeeded=False, error=_LAST_RESORT_ERROR
            )
            db.commit()
        except Exception:
            log.exception("worker: also failed to finalize job %s", item.job_id)
            db.rollback()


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
