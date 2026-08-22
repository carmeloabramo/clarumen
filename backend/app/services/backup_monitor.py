"""Detect a backup that stopped happening.

`app/cron.py` emails when a backup FAILS. That cannot catch the failure that
actually worries you: a cron that stops being **invoked** never fails, because
it never runs. Render's cron-failure notification has the same blind spot — it
reports runs that errored, not runs that did not occur.

**The cron cannot check itself.** If it is not running, it is not running to
notice. So this lives in the worker: a separate process, already running
continuously, that reads what the cron recorded in `backup_runs`.

**Its limit, stated plainly.** If Render is down the worker is down too and this
is silent — but that case is covered by the Uptime Kuma monitor on the NAS,
which polls `/api/health/ready` from outside the platform. The gap closed here
is specifically *"Render is fine, the cron is not running"*, which nothing else
sees. A fully off-platform version (a scheduled GitHub workflow reading R2
directly) would also survive Render being down, at the cost of putting R2
credentials in GitHub secrets. Worth revisiting if this proves insufficient.

**Silence when backups were never configured.** The worker cannot see the
`BACKUP_*` variables — they are scoped to `clarumen-cron` by design — so it
cannot ask "is this set up?". It does not need to: an EMPTY `backup_runs` means
no backup ever ran, which is indistinguishable from "not configured yet", and
paging nightly about a feature nobody switched on is how alert channels die.
Only a history that *used* to contain successes and now has none recently is
evidence of something breaking.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.backup_run import BackupRun

log = logging.getLogger(__name__)

# The cron runs daily. 48h means at least two consecutive runs were missed or
# failed — one late run is not yet a gap, and alerting on it would train the
# reader to discount the channel.
STALE_AFTER_HOURS = 48

# At most one page per day while the condition persists. The check itself runs
# more often than this so the alert lands promptly the first time, but a
# sustained outage must not produce an email every few hours.
ALERT_DEBOUNCE_HOURS = 24


def evaluate(
    db: Session, *, now: datetime | None = None, last_alert_at: datetime | None = None
) -> tuple[bool, float | None]:
    """Return `(should_alert, hours_since_last_success)`.

    Pure decision logic, separated from IO so the branch table can be tested
    directly — the interesting cases here are all about *not* alerting.
    """
    now = now or datetime.now(UTC)

    total = db.execute(select(func.count()).select_from(BackupRun)).scalar() or 0
    if total == 0:
        # Never ran. Cannot distinguish "not configured" from "broken since
        # forever", so stay quiet — see the module docstring.
        return False, None

    last_ok = db.execute(
        select(BackupRun.started_at)
        .where(BackupRun.ok.is_(True))
        .order_by(BackupRun.started_at.desc())
        .limit(1)
    ).scalar()

    if last_ok is None:
        # Attempts exist but none ever succeeded. Every one of those already
        # emailed at the time, so this is not a new signal — and re-alerting
        # would double up on a channel that already fired.
        return False, None

    age_h = (now - last_ok).total_seconds() / 3600.0
    if age_h < STALE_AFTER_HOURS:
        return False, age_h

    if last_alert_at is not None and (now - last_alert_at) < timedelta(
        hours=ALERT_DEBOUNCE_HOURS
    ):
        return False, age_h

    return True, age_h


def check_and_alert(db: Session, *, last_alert_at: datetime | None = None) -> datetime | None:
    """Run the check; page if stale. Returns the new debounce timestamp.

    Never raises: this is a monitoring sidecar inside the worker's loop and must
    not be able to take down assessment processing.
    """
    try:
        should, age_h = evaluate(db, last_alert_at=last_alert_at)
        if not should:
            return last_alert_at
        from app.services import mailer

        mailer.send_backup_stale_alert(hours=age_h or 0.0)
        log.error("backup staleness: no successful backup in %.0fh — paged", age_h or 0.0)
        return datetime.now(UTC)
    except Exception:
        log.warning("backup staleness check failed (non-critical)", exc_info=True)
        return last_alert_at
