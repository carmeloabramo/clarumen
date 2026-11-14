"""The coach's before-session brief (services/practice_brief.py).

Pure builders, tested over plain objects. The loader in front of them
(`build_brief`) and the endpoints are covered against real Postgres in
tests/integration/test_practice_pg.py.
"""
from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from uuid import uuid4

from app.services import practice_brief as pb

NOW = datetime(2026, 11, 14, 9, 0, tzinfo=UTC)
SINCE = NOW - timedelta(days=7)
BEFORE = SINCE - timedelta(days=3)
AFTER = SINCE + timedelta(days=2)


def _ach(title, created_at, metric="30%"):
    return NS(title=title, created_at=created_at, metric=metric)


def _job(status, **kw):
    base = dict(
        id=uuid4(), title="Role", company="Acme", status=status, applied_at=None,
        outcome_reason=None, outcome_recorded_at=None, outcome_note="PRIVATE NOTE",
        notes="PRIVATE NOTES", assessment_md="PRIVATE ASSESSMENT",
    )
    base.update(kw)
    return NS(**base)


# ── profile ──────────────────────────────────────────────────────────────────


def test_profile_counts_and_flags_what_is_new() -> None:
    out = pb.profile_section(
        career_base=NS(content_md="# Base", updated_at=AFTER),
        roles=[NS(), NS()],
        achievements=[
            _ach("Old", BEFORE),
            _ach("Newer", AFTER),
            _ach("Newest", AFTER + timedelta(hours=1), metric=""),
        ],
        since=SINCE,
    )
    assert out["roles"] == 2 and out["achievements"] == 3
    assert out["career_base_changed"] is True
    assert out["new_achievements"] == ["Newest", "Newer"]
    assert out["new_achievements_count"] == 2
    assert out["achievements_without_metric"] == 1


def test_profile_with_nothing_yet() -> None:
    out = pb.profile_section(career_base=None, roles=[], achievements=[], since=SINCE)
    assert out["has_career_base"] is False
    assert out["career_base_changed"] is False
    assert out["new_achievements"] == []


def test_new_lists_are_capped_but_the_count_is_not() -> None:
    many = [_ach(f"A{i}", AFTER + timedelta(minutes=i)) for i in range(12)]
    out = pb.profile_section(career_base=None, roles=[], achievements=many, since=SINCE)
    assert len(out["new_achievements"]) == pb.MAX_ITEMS
    assert out["new_achievements_count"] == 12


def test_without_a_since_marker_nothing_is_flagged_as_new() -> None:
    """A coach who has never marked the client as reviewed sees a whole
    workspace that is new to them — flagging every row would be noise."""
    out = pb.profile_section(
        career_base=NS(content_md="x", updated_at=AFTER),
        roles=[], achievements=[_ach("A", AFTER)], since=None,
    )
    assert out["career_base_changed"] is False
    assert out["new_achievements_count"] == 0


def test_naive_and_aware_timestamps_compare() -> None:
    """Some columns are TIMESTAMP WITHOUT TIME ZONE (jobs.applied_at)."""
    out = pb.search_section(
        jobs=[_job("applied", applied_at=AFTER.replace(tzinfo=None))], since=SINCE
    )
    assert out["applied_since_count"] == 1


# ── strategy ─────────────────────────────────────────────────────────────────


def test_strategy_lists_only_filled_cvs_and_flags_changes() -> None:
    out = pb.strategy_section(
        positioning=NS(content_md="I am…", updated_at=AFTER),
        career_brief=NS(content_md="Brief", composed_at=BEFORE),
        master_cvs=[
            NS(variant="slot_1", title="PM", content_md="# CV", updated_at=AFTER),
            NS(variant="slot_2", title="", content_md="   ", updated_at=AFTER),
        ],
        since=SINCE,
    )
    assert out["positioning_changed"] is True
    assert out["has_career_brief"] is True and out["career_brief_changed"] is False
    assert [cv["variant"] for cv in out["master_cvs"]] == ["slot_1"]
    assert out["master_cvs"][0]["changed"] is True


def test_an_empty_positioning_doc_is_not_reported_as_changed() -> None:
    """Seeded-but-empty rows have an updated_at; that is not client activity."""
    out = pb.strategy_section(
        positioning=NS(content_md="", updated_at=AFTER),
        career_brief=None, master_cvs=[], since=SINCE,
    )
    assert out["has_positioning"] is False and out["positioning_changed"] is False


# ── search ───────────────────────────────────────────────────────────────────


def test_search_summarises_the_pipeline() -> None:
    interview = _job("interview", title="Staff PM", company="Globex")
    jobs = [
        _job("to_assess"),
        _job("applied", applied_at=AFTER, title="PM", company="Initech"),
        _job("applied", applied_at=BEFORE),
        interview,
        _job("offer"),
        _job("offer", outcome_reason="declined", outcome_recorded_at=BEFORE),
        _job("rejected", outcome_reason="after_cv", outcome_recorded_at=AFTER, title="Lead"),
    ]
    out = pb.search_section(jobs=jobs, since=SINCE)
    assert out["total"] == 7
    assert out["by_status"] == {
        "to_assess": 1, "applied": 2, "interview": 1, "offer": 2, "rejected": 1,
    }
    assert [j["title"] for j in out["in_interview"]] == ["Staff PM"]
    assert len(out["open_offers"]) == 1  # the declined offer is not open
    assert [j["title"] for j in out["applied_since"]] == ["PM"]
    assert out["outcomes_since"] == [
        {"id": jobs[-1].id, "title": "Lead", "company": "Acme", "outcome_reason": "after_cv"}
    ]


def test_search_never_carries_the_clients_private_text() -> None:
    out = pb.search_section(
        jobs=[_job("rejected", outcome_reason="passed", outcome_recorded_at=AFTER,
                   applied_at=AFTER)],
        since=SINCE,
    )
    assert "PRIVATE" not in repr(out)


# ── stage ────────────────────────────────────────────────────────────────────


def _profile(**kw):
    return {"has_career_base": False, "roles": 0, "achievements": 0, **kw}


def _strategy(**kw):
    return {"has_positioning": False, "has_career_brief": False, "master_cvs": [], **kw}


def _search(**kw):
    return {"by_status": {"to_assess": 0, "applied": 0, "interview": 0, "offer": 0,
                          "rejected": 0, **kw}}


def test_stage_is_unknown_when_nothing_is_shared() -> None:
    assert pb.stage(profile=None, strategy=None, search=None) == "unknown"


def test_stage_follows_the_furthest_visible_activity() -> None:
    assert pb.stage(profile=_profile(), strategy=None, search=None) == "starting"
    assert pb.stage(profile=_profile(roles=2), strategy=None, search=None) == "profile"
    assert pb.stage(
        profile=_profile(roles=2), strategy=_strategy(has_positioning=True), search=_search()
    ) == "strategy"
    assert pb.stage(
        profile=_profile(roles=2), strategy=_strategy(has_positioning=True),
        search=_search(applied=1),
    ) == "search"


def test_saved_but_unapplied_jobs_are_not_an_active_search() -> None:
    assert pb.stage(profile=None, strategy=None, search=_search(to_assess=4)) == "starting"


# ── what the module is allowed to touch ──────────────────────────────────────


def test_the_brief_never_imports_what_cannot_be_shared() -> None:
    """Not "does not return" — does not query. AI-coach sessions and memory,
    mood, reflections and personality results have no share scope, so the
    brief builder must not even import their models."""
    src = Path(pb.__file__).read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
            imported.update(f"{node.module}.{a.name}" for a in node.names)
    forbidden = (
        "coach_session", "coach_memory", "coach_commitment", "coach_extraction",
        "mood", "reflection", "PersonalityResult", "mock_interview", "refusal",
    )
    hits = sorted(i for i in imported if any(f in i for f in forbidden))
    assert hits == []
