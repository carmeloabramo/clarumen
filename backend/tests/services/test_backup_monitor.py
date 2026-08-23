"""Backup staleness detection (`app/services/backup_monitor.py`).

Catches the one backup failure no failure-detector can: a cron that stops being
**invoked** never errors, so nothing — not our own failure email, not Render's
cron-failure notification — ever fires.

Most of these tests are about *not* alerting. That is deliberate: the value of a
monitoring channel is destroyed faster by false pages than by a missed one, and
three of the four quiet cases below look superficially like problems.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from app.services import backup_monitor
from app.services.backup_monitor import STALE_AFTER_HOURS, evaluate

NOW = datetime(2026, 8, 22, 12, 0, tzinfo=UTC)


def _db(*, total: int, last_ok: datetime | None) -> MagicMock:
    """Stub the two queries `evaluate` makes, in order: COUNT then last success."""
    results = iter([total, last_ok])
    db = MagicMock()
    db.execute.side_effect = lambda *_a, **_k: MagicMock(scalar=lambda: next(results))
    return db


class TestStaysQuiet:
    def test_no_runs_at_all(self) -> None:
        """Empty table is indistinguishable from "not configured yet". The
        worker cannot see the BACKUP_* variables — they are scoped to the cron
        by design — so it cannot tell the difference, and paging nightly about a
        feature nobody switched on is how alert channels die."""
        should, age = evaluate(_db(total=0, last_ok=None), now=NOW)
        assert should is False and age is None

    def test_attempts_exist_but_none_ever_succeeded(self) -> None:
        """Every one of those attempts already emailed at the time it failed.
        Re-alerting would double up on a channel that has already fired."""
        should, age = evaluate(_db(total=5, last_ok=None), now=NOW)
        assert should is False

    def test_recent_success(self) -> None:
        should, age = evaluate(_db(total=9, last_ok=NOW - timedelta(hours=3)), now=NOW)
        assert should is False and age == pytest.approx(3.0)

    def test_one_late_run_is_not_yet_a_gap(self) -> None:
        """The cron is daily, so 30h means one run slipped. Alerting there would
        fire on ordinary lateness and teach the reader to ignore the channel.
        The threshold is two missed runs, not one."""
        should, _ = evaluate(_db(total=9, last_ok=NOW - timedelta(hours=30)), now=NOW)
        assert should is False

    def test_debounced_within_the_window(self) -> None:
        """Stale and already paged 2h ago — a sustained outage must not produce
        an email every check interval."""
        should, age = evaluate(
            _db(total=9, last_ok=NOW - timedelta(hours=72)),
            now=NOW,
            last_alert_at=NOW - timedelta(hours=2),
        )
        assert should is False and age == pytest.approx(72.0)


class TestAlerts:
    def test_stale_past_the_threshold(self) -> None:
        should, age = evaluate(_db(total=9, last_ok=NOW - timedelta(hours=50)), now=NOW)
        assert should is True and age == pytest.approx(50.0)

    def test_alerts_again_once_the_debounce_expires(self) -> None:
        """A condition that persists for days should page daily, not once and
        then never again — silence after the first alert reads as resolution."""
        should, _ = evaluate(
            _db(total=9, last_ok=NOW - timedelta(hours=100)),
            now=NOW,
            last_alert_at=NOW - timedelta(hours=25),
        )
        assert should is True

    def test_threshold_boundary_is_exclusive_below(self) -> None:
        just_under = evaluate(
            _db(total=9, last_ok=NOW - timedelta(hours=STALE_AFTER_HOURS - 1)), now=NOW)[0]
        just_over = evaluate(
            _db(total=9, last_ok=NOW - timedelta(hours=STALE_AFTER_HOURS + 1)), now=NOW)[0]
        assert just_under is False and just_over is True


def _stale_by(hours: float) -> datetime:
    """`last_ok` anchored to the REAL clock, for the `check_and_alert` tests.

    Unlike `evaluate`, `check_and_alert` takes no `now` — it calls `evaluate`
    without one, so the real clock is always used. Anchoring its fixtures to the
    frozen `NOW` above therefore compares a fixed timestamp against a moving one,
    and the computed age grows by an hour every real hour.

    That is exactly how this file broke on 2026-08-23: `last_ok=NOW - 60h` with
    `approx(60, abs=24)` passed for 48 hours and then failed every run
    afterwards, on a docs-only PR that touched nothing. The wide tolerance was
    not slack — it was an expiry date.
    """
    return datetime.now(UTC) - timedelta(hours=hours)


class TestCheckAndAlertIsSafe:
    def test_sends_and_returns_a_new_debounce_stamp(self, monkeypatch) -> None:
        sent: list[dict] = []
        monkeypatch.setattr("app.services.mailer.send_backup_stale_alert",
                            lambda **kw: sent.append(kw))
        stamp = backup_monitor.check_and_alert(_db(total=9, last_ok=_stale_by(60)))
        # abs=1, not abs=24: with both sides on the same clock the only slack
        # needed is test runtime. A tolerance wide enough to hide a drifting
        # anchor is a tolerance wide enough to hide a real regression.
        assert len(sent) == 1 and sent[0]["hours"] == pytest.approx(60, abs=1)
        assert stamp is not None, "the debounce stamp must advance or it will page every check"

    def test_a_failed_send_does_not_advance_the_debounce(self, monkeypatch) -> None:
        """If the page could not be delivered, the condition is still unreported —
        advancing the debounce would suppress the retry and lose the alert
        entirely."""
        monkeypatch.setattr("app.services.mailer.send_backup_stale_alert",
                            MagicMock(side_effect=RuntimeError("resend down")))
        prior = _stale_by(48)
        stamp = backup_monitor.check_and_alert(
            _db(total=9, last_ok=_stale_by(60)), last_alert_at=prior)
        assert stamp == prior

    def test_never_raises(self, monkeypatch) -> None:
        """A monitoring sidecar inside the worker's loop must not be able to take
        down assessment processing."""
        db = MagicMock()
        db.execute.side_effect = RuntimeError("database gone")
        assert backup_monitor.check_and_alert(db) is None


class TestWorkerWiring:
    """The loop must exist, run unconditionally, and defer its first check.

    Wiring is where monitors quietly die: a thread that is never started, or is
    gated on the wrong flag, looks identical to one that has nothing to report.
    """

    def test_loop_is_registered_unconditionally(self) -> None:
        """NOT gated on `retention_in_worker`. That flag decides where the
        maintenance SWEEP runs; this watches a cron in a different process, and
        on Render — where the flag is false — is exactly where it is needed."""
        import inspect

        from app import worker

        src = inspect.getsource(worker.main)
        assert "_backup_staleness_loop" in src, "the loop is never started"
        gated = src.split("if settings.retention_in_worker:")[-1].split("\n")[1]
        assert "_backup_staleness_loop" not in gated, (
            "the staleness loop must not be gated on retention_in_worker"
        )

    def test_first_check_is_deferred(self) -> None:
        """On a cold start the worker and cron come up together. Checking
        immediately would report the worker's own startup as a backup outage."""
        import inspect

        from app import worker

        src = inspect.getsource(worker._backup_staleness_loop)
        before_loop = src.split("while not _stop.is_set():")[0]
        assert "_stop.wait(" in before_loop, (
            "the first check must be deferred by one interval"
        )
