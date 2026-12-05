"""Memory dates (migration 0225): what the compactor and the coach see.

The compactor is told TODAY and each entry's dates, with expired entries
marked; the coach's memory block carries a month-level "as of" and flags
expired lines. Real-Postgres coverage of the writes is in
`tests/integration/test_coach_memory_dates_pg.py`.
"""

from __future__ import annotations

import uuid
from datetime import date
from types import SimpleNamespace

from app.agents.coach_memory import (
    _parse_valid_until,
    _plan_operations,
    _render_entries_for_prompt,
    is_expired,
)

TODAY = date(2026, 12, 5)


def _entry(text="Interviewing at Acme", *, observed=date(2026, 11, 3), until=None, pinned=False):
    return SimpleNamespace(
        id=uuid.uuid4(), text=text, context="coach", pinned=pinned,
        observed_at=observed, valid_until=until,
    )


def test_valid_until_parses_iso_dates():
    assert _parse_valid_until("2026-12-10", TODAY) == date(2026, 12, 10)
    assert _parse_valid_until("2026-12-10T00:00:00Z", TODAY) == date(2026, 12, 10)


def test_unusable_valid_until_is_dropped_not_fatal():
    for raw in (None, "", "next week", "2026-13-40", 20261210, "2040-01-01"):
        assert _parse_valid_until(raw, TODAY) is None, raw


def test_valid_until_rides_on_add_and_replace():
    existing = _entry()
    plan, rejected = _plan_operations(
        [
            {
                "op": "add", "layer": "context", "text": "Offer from Beta",
                "valid_until": "2026-12-20",
            },
            {
                "op": "replace", "id": str(existing.id), "text": "Interviewed at Acme",
                "valid_until": "soon",
            },
        ],
        {str(existing.id): existing},
        TODAY,
    )
    assert rejected == []
    assert plan[0] == ("add", "context", "Offer from Beta", date(2026, 12, 20))
    assert plan[1] == ("replace", existing, "Interviewed at Acme", None), (
        "a bad date drops the date, never the fact"
    )


def test_compactor_sees_dates_and_expired_marker():
    live = _entry("Offer deadline Friday", until=date(2026, 12, 12))
    gone = _entry("Interview at Acme on Monday", until=date(2026, 11, 30))
    plain = _entry("Wants to stay in Milan", observed=date(2026, 10, 1))
    out = _render_entries_for_prompt([live, gone, plain], TODAY)
    lines = out.splitlines()
    assert "(as of 2026-11-03; until 2026-12-12): Offer deadline Friday" in lines[0]
    assert "[EXPIRED]" not in lines[0]
    assert "[EXPIRED]" in lines[1]
    assert lines[2].endswith("(as of 2026-10-01): Wants to stay in Milan")


def test_expiry_is_strictly_after_the_date():
    assert not is_expired(_entry(until=TODAY), TODAY)
    assert is_expired(_entry(until=date(2026, 12, 4)), TODAY)
    assert not is_expired(_entry(until=None), TODAY)
