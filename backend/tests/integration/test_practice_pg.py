"""Real-Postgres guarantees behind the coach–client link (migrations 0203/0204).

The rules are tested on SQLite in tests/services/test_practice.py; this file
covers what only the real schema can prove: the FK cascades that make account
erasure complete, and the constraints that hold even if application code is
wrong. Runs in the CI `backend-pg` job (marker `pg_integration`), migrations
applied.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.models.account import Account
from app.models.practitioner_link import PractitionerLink
from app.services import practice

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def _pair(db):
    tag = uuid4().hex[:10]
    coach = Account(email=f"coach-{tag}@example.test", is_practitioner=True)
    client = Account(email=f"client-{tag}@example.test")
    db.add_all([coach, client])
    db.commit()
    return coach, client


def _ids(*accounts) -> tuple:
    """Read the ids while the session is still usable. After a failed commit
    the instances are expired and touching `.id` would try to reload them on
    a transaction that needs a rollback first (PendingRollbackError)."""
    return tuple(a.id for a in accounts)


def _cleanup(db, *account_ids) -> None:
    db.rollback()
    for aid in account_ids:
        row = db.get(Account, aid)
        if row is not None:
            db.delete(row)
    db.commit()


def test_new_accounts_default_to_not_a_coach(db) -> None:
    a = Account(email=f"plain-{uuid4().hex[:10]}@example.test")
    db.add(a)
    db.commit()
    db.refresh(a)
    assert a.is_practitioner is False
    _cleanup(db, a.id)


def test_full_lifecycle_against_the_real_schema(db) -> None:
    coach, client = _pair(db)
    link, _ = practice.invite(db, coach, client.email, "hello")
    db.commit()
    assert practice.has_pending_invite(db, client.email) is True

    practice.accept(
        db, client, link.id, share_profile=True, share_strategy=False, share_search=False
    )
    db.commit()
    assert practice.resolve_client_access(db, coach.id, link.id, "profile").id == link.id
    with pytest.raises(practice.PracticeError):
        practice.resolve_client_access(db, coach.id, link.id, "search")

    practice.revoke_by_client(db, client, link.id)
    db.commit()
    with pytest.raises(practice.PracticeError):
        practice.resolve_client_access(db, coach.id, link.id, "profile")
    _cleanup(db, coach.id, client.id)


@pytest.mark.parametrize("who", ["client", "coach"])
def test_deleting_either_account_deletes_the_link(db, who: str) -> None:
    coach, client = _pair(db)
    link, _ = practice.invite(db, coach, client.email)
    db.commit()
    practice.accept(
        db, client, link.id, share_profile=True, share_strategy=True, share_search=True
    )
    db.commit()
    link_id, coach_id, client_id = link.id, coach.id, client.id

    db.delete(client if who == "client" else coach)
    db.commit()
    db.expire_all()
    assert db.execute(
        select(PractitionerLink.id).where(PractitionerLink.id == link_id)
    ).scalar_one_or_none() is None
    _cleanup(db, coach_id, client_id)


def test_an_active_link_must_name_a_client(db) -> None:
    coach, client = _pair(db)
    coach_id, client_id = _ids(coach, client)
    client_email = client.email
    db.add(PractitionerLink(
        practitioner_account_id=coach_id, client_email=client_email, status="active",
    ))
    with pytest.raises(IntegrityError):
        db.commit()
    _cleanup(db, coach_id, client_id)


def test_one_row_per_coach_and_address(db) -> None:
    coach, client = _pair(db)
    coach_id, client_id = _ids(coach, client)
    client_email = client.email
    db.add(PractitionerLink(practitioner_account_id=coach_id, client_email=client_email))
    db.commit()
    db.add(PractitionerLink(practitioner_account_id=coach_id, client_email=client_email))
    with pytest.raises(IntegrityError):
        db.commit()
    _cleanup(db, coach_id, client_id)


def test_status_is_constrained(db) -> None:
    coach, client = _pair(db)
    coach_id, client_id = _ids(coach, client)
    client_email = client.email
    db.add(PractitionerLink(
        practitioner_account_id=coach_id, client_email=client_email, status="superuser",
    ))
    with pytest.raises(IntegrityError):
        db.commit()
    _cleanup(db, coach_id, client_id)


# ── B2: the brief and the read endpoints, against the real schema ───────────


def test_brief_loads_only_the_shared_scopes(db) -> None:
    from app.models.achievement import Achievement
    from app.models.job import Job
    from app.models.strategy import PositioningDoc
    from app.services import practice_brief

    coach, client = _pair(db)
    db.add_all([
        Achievement(account_id=client.id, title="Cut costs", metric="30%"),
        PositioningDoc(account_id=client.id, content_md="I help teams ship."),
        Job(account_id=client.id, title="PM", company="Acme", status="applied"),
    ])
    link, _ = practice.invite(db, coach, client.email)
    db.commit()
    practice.accept(
        db, client, link.id, share_profile=True, share_strategy=False, share_search=True
    )
    db.commit()

    brief = practice_brief.build_brief(db, link)
    assert brief["profile"]["achievements"] == 1
    assert brief["strategy"] is None  # not shared — not "empty"
    assert brief["search"]["by_status"]["applied"] == 1
    assert brief["stage"] == "search"

    practice.set_scopes(db, client, link.id, share_search=False, share_profile=False)
    db.commit()
    brief = practice_brief.build_brief(db, link)
    assert (brief["profile"], brief["strategy"], brief["search"]) == (None, None, None)
    assert brief["stage"] == "unknown"
    _cleanup(db, coach.id, client.id)


def test_read_endpoints_enforce_scope_and_ownership_over_http(db) -> None:
    """End to end through the real app and dependency chain: a coach reads
    exactly what is shared, 404s on what is not, and cannot reach another
    client's job through their own link."""
    from fastapi.testclient import TestClient

    from app.api.deps import current_account_id
    from app.main import app
    from app.models.job import Job

    coach, client = _pair(db)
    other = Account(email=f"other-{uuid4().hex[:10]}@example.test")
    db.add(other)
    db.commit()
    mine = Job(account_id=client.id, title="PM", company="Acme", status="applied",
               tailored_cv_md="# CV", notes="private note")
    theirs = Job(account_id=other.id, title="Secret", company="Other", status="applied",
                 tailored_cv_md="# Other CV")
    db.add_all([mine, theirs])
    link, _ = practice.invite(db, coach, client.email)
    db.commit()
    practice.accept(
        db, client, link.id, share_profile=False, share_strategy=False, share_search=True
    )
    db.commit()
    ids = (coach.id, client.id, other.id)
    link_id, mine_id, theirs_id, coach_id = link.id, mine.id, theirs.id, coach.id

    app.dependency_overrides[current_account_id] = lambda: coach_id
    try:
        http = TestClient(app)
        base = f"/api/practice/clients/{link_id}"
        assert http.get(base).status_code == 200
        assert http.get(f"{base}/search").status_code == 200
        body = http.get(f"{base}/search/{mine_id}").json()
        assert body["tailored_cv_md"] == "# CV"
        assert "private note" not in repr(body)
        # Scopes that are off.
        assert http.get(f"{base}/profile").status_code == 404
        assert http.get(f"{base}/strategy").status_code == 404
        # Another account's job through this coach's own link.
        assert http.get(f"{base}/search/{theirs_id}").status_code == 404

        # The client stops sharing: everything goes dark at once.
        practice.revoke_by_client(db, db.get(Account, ids[1]), link_id)
        db.commit()
        for path in ("", "/search", f"/search/{mine_id}"):
            assert http.get(f"{base}{path}").status_code == 404

        # An account that is not a coach cannot use the surface at all.
        app.dependency_overrides[current_account_id] = lambda: ids[2]
        assert http.get("/api/practice/clients").status_code == 403
    finally:
        app.dependency_overrides.pop(current_account_id, None)
    _cleanup(db, *ids)
