"""Unit tests for the derived `Achievement.needs_metric` flag.

`needs_metric` drives the "Add a number" nudge in the Achievements UI. It is
true only when the achievement has no quantified impact AND the gap has not been
dismissed (golden-rule 4: a genuinely qualitative achievement can be marked
"not applicable"). Pure property — no DB needed.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.models.achievement import Achievement


def _ach(metric, dismissed=None) -> Achievement:
    return Achievement(metric=metric, metric_dismissed_at=dismissed)


def test_null_metric_undismissed_needs_a_number():
    assert _ach(None).needs_metric is True


def test_empty_and_whitespace_metric_count_as_missing():
    assert _ach("").needs_metric is True
    assert _ach("   ").needs_metric is True


def test_present_metric_does_not_need_a_number():
    assert _ach("cut latency 60%").needs_metric is False


def test_dismissed_gap_is_not_flagged_even_when_metric_empty():
    assert _ach(None, dismissed=datetime.now(UTC)).needs_metric is False


def test_present_metric_overrides_dismissal_state():
    # A real number is the strongest signal; dismissal is irrelevant once set.
    assert _ach("5x", dismissed=datetime.now(UTC)).needs_metric is False
