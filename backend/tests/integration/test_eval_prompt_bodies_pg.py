"""Real-Postgres guard: the prompt bodies evals use equal what migrations seed.

Runs in the CI `backend-pg` job after `alembic upgrade head`. For every
seeded kind that has an audit migration, the body `tests/evals/prompt_bodies`
resolves from the migration files must byte-equal `prompt_templates.content`.
If it doesn't, the evals are testing a different prompt than production
(the failure mode that left the topic-classifier evals running against a
17-char string until 2026-12).
"""
from __future__ import annotations

import pytest
from sqlalchemy import text

from app.db import SessionLocal
from tests.evals.prompt_bodies import PromptBodyError, latest_db_body

pytestmark = pytest.mark.pg_integration

# Must always resolve: the eval suites load these.
_REQUIRED = {
    "safety_distress", "topic_classifier", "tailoring", "cv_composer", "career_base_extract",
}


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def test_eval_bodies_match_migrated_prompts(db) -> None:
    rows = dict(db.execute(text("SELECT kind, content FROM prompt_templates")).all())
    assert rows, "no prompt_templates seeded - did `alembic upgrade head` run?"

    mismatched, unresolved = [], []
    for kind, content in sorted(rows.items()):
        try:
            body = latest_db_body(kind)
        except PromptBodyError:
            unresolved.append(kind)
            continue
        if body != content:
            mismatched.append(f"{kind} (eval {len(body)} chars, db {len(content)} chars)")

    assert not mismatched, f"eval prompt bodies differ from the migrated DB: {mismatched}"
    missing_required = _REQUIRED & set(unresolved)
    assert not missing_required, f"eval-required kinds did not resolve: {sorted(missing_required)}"


def test_drift_endpoint_reports_matches_then_differs(db) -> None:
    from uuid import uuid4

    from app.api.admin import prompt_drift

    out = {r.kind: r for r in prompt_drift(_=uuid4(), db=db)}
    assert out["topic_classifier"].status == "matches"
    assert out["topic_classifier"].baseline_migration
    assert out["coach_commitment_extract"].status == "no_baseline"
    assert not any(r.status == "differs" for r in out.values()), (
        "a freshly migrated DB must match every baseline"
    )

    # Simulate an edit made in /admin/prompts (not committed).
    db.execute(
        text("UPDATE prompt_templates SET content = content || ' edited' WHERE kind = :k"),
        {"k": "topic_classifier"},
    )
    try:
        edited = {r.kind: r for r in prompt_drift(_=uuid4(), db=db)}
        assert edited["topic_classifier"].status == "differs"
    finally:
        db.rollback()
