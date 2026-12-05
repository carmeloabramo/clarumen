"""Process-local counters for classifier fail-open events.

Both the distress (safety.py) and topic (topic_classifier.py) classifiers fail
OPEN on any error — a deliberate availability trade-off, but it means an outage
silently drops a safety layer, and a single Haiku outage drops BOTH at once.
They already log at WARNING; this adds a counter the admin Health page reads so
a spike is visible at a glance during the launch window, when nobody is tailing
logs in real time.

Process-local and reset on restart by design — a "is something failing right
now?" signal, not durable telemetry. The classifiers run in the api process
(coach turns + synthesis), the same process that serves /admin/health, so the
count is consistent for that path.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque

log = logging.getLogger(__name__)

_lock = threading.Lock()
_counts: dict[str, int] = {"safety_distress": 0, "topic_classifier": 0}

# Fail-open alert (2026-12-05): a counter on the Health page only helps if
# someone looks. When a classifier fails open ALERT_THRESHOLD times within
# ALERT_WINDOW_S, log at ERROR and email the founder, at most once per
# ALERT_COOLDOWN_S per classifier. Process-local like the counters.
ALERT_THRESHOLD = 5
ALERT_WINDOW_S = 10 * 60
ALERT_COOLDOWN_S = 60 * 60
_recent: dict[str, deque[float]] = {}
_last_alert: dict[str, float] = {}


def _send_alert(classifier: str, count: int) -> None:
    try:
        from app.services import mailer

        mailer.send_classifier_fail_open_alert(
            classifier=classifier, count=count, window_minutes=ALERT_WINDOW_S // 60
        )
    except Exception:
        log.warning("classifier fail-open alert email failed", exc_info=True)


def record_fail_open(classifier: str, *, now: float | None = None) -> bool:
    """Increment the fail-open counter for a classifier ('safety_distress' or
    'topic_classifier'). Returns True when this call raised an alert. Never
    raises — a counter must not break a safety path."""
    try:
        t = time.monotonic() if now is None else now
        with _lock:
            _counts[classifier] = _counts.get(classifier, 0) + 1
            window = _recent.setdefault(classifier, deque())
            window.append(t)
            while window and t - window[0] > ALERT_WINDOW_S:
                window.popleft()
            last = _last_alert.get(classifier)
            fire = len(window) >= ALERT_THRESHOLD and (
                last is None or t - last >= ALERT_COOLDOWN_S
            )
            if fire:
                _last_alert[classifier] = t
                count = len(window)
        if not fire:
            return False
        log.error(
            "%s failed open %d times in %d min: safety layer degraded",
            classifier, count, ALERT_WINDOW_S // 60,
        )
        # Off the request thread: the classifier already cost this user a
        # timeout, the email must not add another.
        threading.Thread(target=_send_alert, args=(classifier, count), daemon=True).start()
        return True
    except Exception:
        return False


def snapshot() -> dict[str, int]:
    """Return a copy of the counters for the admin health endpoint."""
    with _lock:
        return dict(_counts)
