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
