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

import threading

_lock = threading.Lock()
_counts: dict[str, int] = {"safety_distress": 0, "topic_classifier": 0}


def record_fail_open(classifier: str) -> None:
    """Increment the fail-open counter for a classifier ('safety_distress' or
    'topic_classifier'). Never raises — a counter must not break a safety path."""
    with _lock:
        _counts[classifier] = _counts.get(classifier, 0) + 1


def snapshot() -> dict[str, int]:
    """Return a copy of the counters for the admin health endpoint."""
    with _lock:
        return dict(_counts)
