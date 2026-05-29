"""Unit tests for the career-base extract → achievements persistence helper.

`_persist_extracted_achievements` is the fix for the laundry-list/no-numbers
regression: the `career_base_extract` prompt (migration 0110) captures source
figures into each role's nested `achievements[]`, but the import endpoint used
to drop them — only CareerRole rows were saved. These tests pin the mapping
(`text` -> `title`), metric/skills passthrough, role linkage, and the
skip-invalid-but-keep-going behaviour. No DB or LLM: a fake session records the
ORM objects the helper would add (clean inputs never trigger injection_filter
writes, so a bare `.add` collector is enough).
"""

from __future__ import annotations

from uuid import uuid4

from app.api.career_base import (
    ExtractedAchievementIn,
    ExtractResult,
    _persist_extracted_achievements,
)


class _FakeSession:
    """Minimal Session stand-in: only `.add` is exercised by the helper for
    clean (non-injection) inputs."""

    def __init__(self) -> None:
        self.added: list[object] = []

    def add(self, obj: object) -> None:
        self.added.append(obj)


def test_maps_text_to_title_and_passes_metric_and_skills():
    db = _FakeSession()
    aid = uuid4()
    role_id = uuid4()
    raw = [
        {
            "text": "Cut deploy time from 40 min to 6 min by rebuilding the CI pipeline",
            "metric": "40 min -> 6 min",
            "skills": ["ci/cd", "platform"],
        }
    ]
    count = _persist_extracted_achievements(db, aid, role_id, raw)
    assert count == 1
    assert len(db.added) == 1
    ach = db.added[0]
    assert ach.title == raw[0]["text"]  # text -> title
    assert ach.metric == "40 min -> 6 min"
    assert ach.skills == ["ci/cd", "platform"]
    assert ach.role_id == role_id
    assert ach.account_id == aid
    assert ach.context is None


def test_null_metric_is_preserved_not_fabricated():
    db = _FakeSession()
    raw = [{"text": "Owned the on-call rotation", "metric": None, "skills": []}]
    count = _persist_extracted_achievements(db, uuid4(), uuid4(), raw)
    assert count == 1
    assert db.added[0].metric is None  # the deliberate gap survives intact


def test_skips_invalid_entries_but_keeps_valid_ones():
    db = _FakeSession()
    raw = [
        {"text": "Valid one", "metric": None, "skills": []},
        {"metric": "no text field"},          # missing required text -> skip
        "not a dict",                          # non-dict -> skip
        {"text": "", "metric": None},          # empty text fails min_length -> skip
        {"text": "x" * 400},                   # over 300 chars -> skip
        {"text": "Valid two", "skills": ["a"]},
    ]
    count = _persist_extracted_achievements(db, uuid4(), uuid4(), raw)
    assert count == 2
    assert [a.title for a in db.added] == ["Valid one", "Valid two"]


def test_non_list_inputs_create_nothing():
    db = _FakeSession()
    for raw in (None, {}, "achievements", 5):
        assert _persist_extracted_achievements(db, uuid4(), uuid4(), raw) == 0
    assert db.added == []


def test_unknown_fields_are_ignored_not_fatal():
    db = _FakeSession()
    raw = [{"text": "Has extra keys", "metric": "5x", "skills": [], "confidence": 0.9}]
    assert _persist_extracted_achievements(db, uuid4(), uuid4(), raw) == 1
    assert db.added[0].metric == "5x"


def test_extracted_achievement_schema_caps_skills_at_twelve():
    parsed = ExtractedAchievementIn(text="t", skills=[str(i) for i in range(12)])
    assert len(parsed.skills) == 12
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ExtractedAchievementIn(text="t", skills=[str(i) for i in range(13)])


def test_extract_result_defaults_achievements_created_to_zero():
    assert ExtractResult(created=3, skipped=1).achievements_created == 0
    assert ExtractResult(created=3, skipped=1, achievements_created=7).achievements_created == 7
