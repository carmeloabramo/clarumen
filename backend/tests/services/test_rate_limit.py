"""Stale-bucket eviction in the in-memory rate limiter (Batch 6 P2).

Before the sweep, every key ever rate-limited — including per-IP keys
minted by an auth spray — kept an (eventually empty) deque forever.
These tests pin the three properties that make the sweep safe:

1. fully-expired buckets are dropped on the next check;
2. buckets with in-window stamps survive (eviction can never resurrect
   a tripped limit);
3. the sweep is throttled to once per `_SWEEP_INTERVAL`.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from uuid import uuid4

import pytest

from app.services import rate_limit as rl


def _fresh_state(monkeypatch, *, keyed=None, accounts=None) -> None:
    monkeypatch.setattr(rl, "_buckets", defaultdict(deque, accounts or {}))
    monkeypatch.setattr(rl, "_keyed_buckets", defaultdict(deque, keyed or {}))
    # "Sweep overdue" must be relative to the live clock: time.monotonic()
    # has an arbitrary origin, and on a freshly booted host (CI runners)
    # it sits below _SWEEP_INTERVAL, so a literal 0.0 reads as "swept
    # moments ago" and throttles the sweep these tests exercise.
    monkeypatch.setattr(rl, "_last_sweep", time.monotonic() - rl._SWEEP_INTERVAL - 1.0)
    monkeypatch.setattr(rl, "_max_keyed_window", float(rl.WINDOW_SECONDS))


def test_fully_expired_keyed_buckets_evicted(monkeypatch) -> None:
    now = time.monotonic()
    _fresh_state(
        monkeypatch,
        keyed={
            ("auth_ip", "1.2.3.4"): deque([now - 7200.0]),  # stale: older than any window
            ("auth_ip", "5.6.7.8"): deque([now - 1.0]),  # fresh: inside every window
        },
    )
    monkeypatch.setattr(rl, "_max_keyed_window", 3600.0)

    rl.check_keyed("auth_email", "x@example.test", max_calls=5, window_seconds=3600)

    assert ("auth_ip", "1.2.3.4") not in rl._keyed_buckets, (
        "fully-expired keyed bucket survived the sweep — idle keys grow unbounded"
    )
    assert ("auth_ip", "5.6.7.8") in rl._keyed_buckets, (
        "in-window keyed bucket was evicted — a tripped limit could be resurrected"
    )


def test_account_buckets_evicted(monkeypatch) -> None:
    now = time.monotonic()
    stale_account = uuid4()
    _fresh_state(
        monkeypatch,
        accounts={stale_account: deque([now - rl.WINDOW_SECONDS - 5.0])},
    )

    rl.check(uuid4())

    assert stale_account not in rl._buckets


def test_tripped_bucket_survives_sweep(monkeypatch) -> None:
    """A bucket at its cap with in-window stamps must keep limiting after
    a sweep — the 429 below proves the stamps survived."""
    now = time.monotonic()
    tripped = deque([now - 10.0] * 5)
    _fresh_state(monkeypatch, keyed={("auth_email", "spam@x.test"): tripped})
    monkeypatch.setattr(rl, "_max_keyed_window", 3600.0)

    rl.check_keyed("auth_ip", "9.9.9.9", max_calls=5, window_seconds=3600)  # triggers sweep

    with pytest.raises(Exception) as exc:
        rl.check_keyed("auth_email", "spam@x.test", max_calls=5, window_seconds=3600)
    assert getattr(exc.value, "status_code", None) == 429


def test_sweep_is_throttled(monkeypatch) -> None:
    now = time.monotonic()
    _fresh_state(monkeypatch, keyed={("auth_ip", "1.2.3.4"): deque([now - 7200.0])})
    monkeypatch.setattr(rl, "_max_keyed_window", 3600.0)
    monkeypatch.setattr(rl, "_last_sweep", now)  # a sweep just ran

    rl.check_keyed("auth_email", "x@example.test", max_calls=5, window_seconds=3600)

    assert ("auth_ip", "1.2.3.4") in rl._keyed_buckets, (
        "sweep ran despite the throttle — every check would pay the full-scan cost"
    )
