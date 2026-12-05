"""Real-Postgres test for the Master CV "empty = all achievements" default.

``compose_master_cv`` now treats a selected role whose entry in
``achievement_ids_by_role`` is absent or empty as "include ALL of that
role's achievements" (the auto-select default). This is the single
chokepoint every compose path flows through, so it fixes coach-built CVs —
``save_synthesis_to_library`` persists ``achievement_ids_by_role={}`` and the
slot previously composed with zero achievement evidence. A power-user's
explicit per-role subset is still honored verbatim.

The LLM call and its context collaborators are monkeypatched so compose
returns the assembled user prompt verbatim — no API key, no prompt_templates
row needed; the assertions read the markdown the model would have seen. Runs
only in the CI ``backend-pg`` job (ARRAY/JSONB + PG-UUID columns don't exist
on the SQLite unit DB).
"""
from __future__ import annotations

from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import text

import app.agents.cv_composer as cv_composer
from app.db import SessionLocal
from app.models.account import Account
from app.models.achievement import Achievement
from app.models.career_role import CareerRole

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


@pytest.fixture()
def account(db):
    a = Account(email=f"cvc-it-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    yield a
    # Cascades to career_roles + achievements (ON DELETE CASCADE / SET NULL).
    db.execute(text("DELETE FROM accounts WHERE id = :id"), {"id": str(a.id)})
    db.commit()


@pytest.fixture()
def echo_llm(monkeypatch):
    """Make compose return the assembled user prompt verbatim, with no API
    key or seeded prompt row. Patches on the cv_composer module namespace
    (the names are imported there from app.agents / app.services)."""
    monkeypatch.setattr(cv_composer, "call", lambda *a, **k: k["user_text"])
    monkeypatch.setattr(cv_composer, "get_prompt", lambda db, kind: "SYSTEM")
    monkeypatch.setattr(cv_composer, "_strategy_context", lambda db, aid, **_kw: "CTX")
    monkeypatch.setattr(cv_composer, "_account_cv_language", lambda db, aid: None)
    monkeypatch.setattr(cv_composer, "_language_directive", lambda lang: None)
    # apply_profile_header prepends a contact header; keep the body intact so
    # the achievement-title assertions below hold.
    monkeypatch.setattr(cv_composer, "apply_profile_header", lambda md, acct: md)


def _role(db, account, **kw) -> CareerRole:
    r = CareerRole(
        account_id=account.id,
        company=kw.get("company", "Acme"),
        title=kw.get("title", "Senior Engineer"),
        start_date=kw.get("start_date", date(2018, 1, 1)),
        end_date=kw.get("end_date"),
        summary=kw.get("summary", "Led the platform team."),
    )
    db.add(r)
    db.commit()
    return r


def _ach(db, account, role, title, metric=None) -> Achievement:
    a = Achievement(account_id=account.id, role_id=role.id, title=title, metric=metric)
    db.add(a)
    db.commit()
    return a


def test_empty_list_includes_all_role_achievements(db, account, echo_llm) -> None:
    """A selected role with no explicit achievement list pulls in ALL of its
    achievements — the coach-CV fix (achievement_ids_by_role={})."""
    role = _role(db, account)
    _ach(db, account, role, "First achievement")
    _ach(db, account, role, "Second achievement")

    out = cv_composer.compose_master_cv(
        db,
        account.id,
        role_ids=[role.id],
        achievement_ids_by_role={},
        target_audience=None,
        positioning_override=None,
    )

    assert "First achievement" in out
    assert "Second achievement" in out


def test_explicit_subset_is_honored(db, account, echo_llm) -> None:
    """When the user (power mode) selects a subset, only those achievements
    reach the composer — the default-fill must NOT override an explicit list."""
    role = _role(db, account)
    keep = _ach(db, account, role, "Kept achievement")
    _ach(db, account, role, "Dropped achievement")

    out = cv_composer.compose_master_cv(
        db,
        account.id,
        role_ids=[role.id],
        achievement_ids_by_role={str(role.id): [str(keep.id)]},
        target_audience=None,
        positioning_override=None,
    )

    assert "Kept achievement" in out
    assert "Dropped achievement" not in out


def test_role_with_no_linked_achievements_composes_cleanly(db, account, echo_llm) -> None:
    """A selected role that has zero achievements linked at all must compose
    without error: roles_needing_defaults loads nothing for it and the prompt
    simply omits the achievement section (not a default-fill failure)."""
    role = _role(db, account, company="Solo Co", title="Founder")

    out = cv_composer.compose_master_cv(
        db,
        account.id,
        role_ids=[role.id],
        achievement_ids_by_role={},
        target_audience=None,
        positioning_override=None,
    )

    assert "Founder at Solo Co" in out
    assert "Selected achievements for this role:" not in out


def test_default_fill_is_per_role(db, account, echo_llm) -> None:
    """Mixed config: one role with an explicit subset, one role left empty.
    The explicit role keeps its subset; the empty role gets all of its own."""
    r_explicit = _role(db, account, company="Acme", title="Staff Engineer")
    keep = _ach(db, account, r_explicit, "Acme kept")
    _ach(db, account, r_explicit, "Acme dropped")

    r_auto = _role(db, account, company="Beta Co", title="Principal Engineer")
    _ach(db, account, r_auto, "Beta auto one")
    _ach(db, account, r_auto, "Beta auto two")

    out = cv_composer.compose_master_cv(
        db,
        account.id,
        role_ids=[r_explicit.id, r_auto.id],
        achievement_ids_by_role={str(r_explicit.id): [str(keep.id)]},
        target_audience=None,
        positioning_override=None,
    )

    assert "Acme kept" in out
    assert "Acme dropped" not in out
    assert "Beta auto one" in out
    assert "Beta auto two" in out
