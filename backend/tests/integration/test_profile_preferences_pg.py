"""Real-Postgres tests for the preferences layer (migration 0227).

The promise under test: say it once, and every agent respects it. Confirmed
preferences appear in the shared strategy block every generation agent reads;
suggested and dismissed ones never do; an account with no preferences gets a
byte-identical block.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.agents import _strategy_context
from app.api import profile as profile_api
from app.db import SessionLocal
from app.models.account import Account
from app.models.profile_preference import ProfilePreference
from app.services import profile_preferences, retention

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
    acct = Account(email=f"prefs-it-{uuid4().hex[:10]}@example.test")
    db.add(acct)
    db.commit()
    aid = acct.id
    yield acct
    db.rollback()
    db.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": str(aid)})
    db.commit()


def _suggest(db, account, text_: str, **kw) -> ProfilePreference:
    p = ProfilePreference(
        account_id=account.id, text=text_, status="suggested", origin="nightly",
        evidence=[{"kind": "job_outcome", "label": "3 roles passed on location"}], **kw,
    )
    db.add(p)
    db.commit()
    return p


def test_no_preferences_leaves_the_strategy_block_unchanged(db, account):
    block = _strategy_context(db, account.id)
    assert profile_preferences.PROMPT_HEADING not in block
    assert 'label="preferences"' not in block


def test_only_confirmed_preferences_reach_the_strategy_block(db, account):
    profile_api.add_preference(
        profile_api.PreferenceCreate(text="Won't relocate from Milan"), aid=account.id, db=db
    )
    _suggest(db, account, "Prefers small companies")
    dismissed = _suggest(db, account, "Avoids consulting")
    profile_api.dismiss_preference(dismissed.id, aid=account.id, db=db)

    block = _strategy_context(db, account.id)
    assert profile_preferences.PROMPT_HEADING in block
    assert "- Won't relocate from Milan" in block
    assert "Prefers small companies" not in block
    assert "Avoids consulting" not in block
    # Wrapped as data, after the authoritative contact block.
    assert block.index('label="contact"') < block.index('label="preferences"')


def test_confirming_a_suggestion_puts_it_in_the_block(db, account):
    p = _suggest(db, account, "British spelling in documents")
    out = profile_api.confirm_preference(p.id, aid=account.id, db=db)
    assert out.status == "confirmed" and out.resolved_at is not None
    assert "- British spelling in documents" in _strategy_context(db, account.id)


def test_editing_a_suggestion_confirms_it_in_the_users_words(db, account):
    p = _suggest(db, account, "Salary floor 70k")
    out = profile_api.edit_preference(
        p.id, profile_api.PreferencePatch(text="  Salary floor  EUR 75k "), aid=account.id, db=db
    )
    assert out.status == "confirmed"
    assert out.text == "Salary floor EUR 75k"


def test_list_hides_dismissed_and_puts_confirmed_first(db, account):
    _suggest(db, account, "Suggested one")
    profile_api.add_preference(
        profile_api.PreferenceCreate(text="Confirmed one"), aid=account.id, db=db
    )
    d = _suggest(db, account, "Dismissed one")
    profile_api.dismiss_preference(d.id, aid=account.id, db=db)
    rows = profile_api.list_preferences(aid=account.id, db=db)
    assert [r.text for r in rows] == ["Confirmed one", "Suggested one"]


def test_state_machine_refuses_bad_transitions(db, account):
    p = _suggest(db, account, "x")
    profile_api.dismiss_preference(p.id, aid=account.id, db=db)
    for fn in (profile_api.confirm_preference, profile_api.dismiss_preference):
        with pytest.raises(HTTPException) as e:
            fn(p.id, aid=account.id, db=db)
        assert e.value.status_code == 409


def test_cap_on_confirmed_preferences(db, account, monkeypatch):
    monkeypatch.setattr(profile_preferences, "MAX_CONFIRMED", 2)
    for t in ("a", "b"):
        profile_api.add_preference(profile_api.PreferenceCreate(text=t), aid=account.id, db=db)
    with pytest.raises(HTTPException) as e:
        profile_api.add_preference(profile_api.PreferenceCreate(text="c"), aid=account.id, db=db)
    assert e.value.status_code == 422
    p = _suggest(db, account, "d")
    with pytest.raises(HTTPException):
        profile_api.confirm_preference(p.id, aid=account.id, db=db)


def test_other_accounts_preferences_are_invisible(db, account):
    other = Account(email=f"prefs-other-{uuid4().hex[:10]}@example.test")
    db.add(other)
    db.commit()
    try:
        p = _suggest(db, other, "Not yours")
        with pytest.raises(HTTPException) as e:
            profile_api.confirm_preference(p.id, aid=account.id, db=db)
        assert e.value.status_code == 404
    finally:
        db.execute(text("DELETE FROM accounts WHERE id = :i"), {"i": str(other.id)})
        db.commit()


def test_check_constraints(db, account):
    db.add(ProfilePreference(account_id=account.id, text="x", status="maybe", origin="user"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_retention_sweeps_stale_suggestions_and_dismissals_not_confirmed(db, account):
    old = datetime.now(UTC) - timedelta(days=91)
    stale = _suggest(db, account, "stale suggestion")
    stale.created_at = old
    gone = _suggest(db, account, "old dismissal")
    gone.status, gone.resolved_at = "dismissed", old
    kept = ProfilePreference(
        account_id=account.id, text="mine", status="confirmed", origin="user",
        created_at=old, resolved_at=old,
    )
    fresh = _suggest(db, account, "fresh suggestion")
    db.add(kept)
    db.commit()
    counts = retention.sweep(db)
    assert counts["preference_suggestions_deleted"] >= 2
    db.expire_all()
    left = {
        p.text
        for p in db.execute(
            select(ProfilePreference).where(ProfilePreference.account_id == account.id)
        ).scalars()
    }
    assert left == {"mine", fresh.text}
