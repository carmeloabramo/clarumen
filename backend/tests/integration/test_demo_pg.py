"""Real-Postgres tests for demo mode (migration 0207, services/demo.py).

The reset touches most of the schema (accounts, roles, achievements with
ARRAY columns, jobs, coach links and actions) and the session flow needs the
real auth_sessions table, so both run only in the CI `backend-pg` job.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import demo_data
from app.db import SessionLocal
from app.main import app
from app.models.account import Account
from app.models.auth_session import AuthSession
from app.models.event import Event
from app.models.practitioner_action import PractitionerAction
from app.models.practitioner_link import PractitionerLink
from app.services import demo, practice_brief
from app.services.session import COOKIE_NAME, encode_session

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def _client(session_id) -> TestClient:
    # A real address: auth_sessions.ip and auth_events.ip are INET, and the
    # default TestClient peer is the string "testclient".
    http = TestClient(app, client=("203.0.113.7", 50000))
    http.cookies.set(COOKIE_NAME, encode_session(str(session_id)))
    return http


def _follow(http: TestClient, response):
    """Carry the session cookie a response set (or cleared) into the next
    request, replacing the old one rather than holding two of the same name."""
    new = response.cookies.get(COOKIE_NAME)
    if COOKIE_NAME in response.headers.get("set-cookie", ""):
        http.cookies.clear()
        if new:
            http.cookies.set(COOKIE_NAME, new)
    return response


def _demo_ids(db) -> set:
    return set(db.execute(select(Account.id).where(Account.is_demo.is_(True))).scalars())


def test_reset_builds_the_cast_and_is_idempotent(db, local_storage) -> None:
    real = Account(email=f"real-{uuid4().hex[:10]}@example.test")
    db.add(real)
    db.commit()
    real_id = real.id

    demo.reset_demo(db)
    first = _demo_ids(db)
    assert len(first) == len(demo_data.PEOPLE)

    demo.reset_demo(db)
    second = _demo_ids(db)
    assert len(second) == len(demo_data.PEOPLE)
    assert first.isdisjoint(second), "a reset recreates, it does not keep old rows"
    assert db.get(Account, real_id) is not None, "a reset never touches real accounts"

    people = {p["key"]: p["account_id"] for p in demo.people(db)}
    links = db.execute(
        select(PractitionerLink).where(
            PractitionerLink.practitioner_account_id == people["coach"]
        )
    ).scalars().all()
    assert len(links) == len(demo_data.CLIENTS)
    assert all(link.status == "active" for link in links)

    maya = next(link for link in links if link.client_account_id == people["maya"])
    brief = practice_brief.build_brief(db, maya)
    assert brief["strategy"] is None, "Maya withholds strategy so 'not shared' is visible"
    assert brief["search"]["by_status"]["interview"] == 1
    assert brief["actions"]["open"] == 2 and brief["actions"]["overdue"] == 1
    assert brief["actions"]["done_since_count"] == 1
    assert brief["profile"]["new_achievements_count"] >= 1

    # Demo accounts left no analytics behind.
    assert db.execute(
        select(func.count()).select_from(Event).where(Event.account_id.in_(second))
    ).scalar() == 0

    db.delete(db.get(Account, real_id))
    db.commit()
    demo.reset_demo(db)  # leave a clean cast for other tests


def test_the_whole_cast_goes_on_wipe_including_actions(db, local_storage) -> None:
    demo.reset_demo(db)
    ids = _demo_ids(db)
    demo._wipe(db)
    assert _demo_ids(db) == set()
    assert db.execute(
        select(func.count()).select_from(PractitionerAction)
        .where(PractitionerAction.client_account_id.in_(ids))
    ).scalar() == 0


def test_enter_switch_exit_over_http(db, local_storage) -> None:
    demo.reset_demo(db)
    people = {p["key"]: p["account_id"] for p in demo.people(db)}

    admin = Account(email=f"admin-{uuid4().hex[:10]}@example.test", is_admin=True)
    real = Account(email=f"user-{uuid4().hex[:10]}@example.test")
    db.add_all([admin, real])
    db.commit()
    admin_session = AuthSession(account_id=admin.id)
    db.add(admin_session)
    db.commit()
    admin_id, real_id, admin_sid = admin.id, real.id, admin_session.id

    http = _client(admin_sid)

    # A real account can never be entered.
    assert http.post(f"/api/admin/demo/enter/{real_id}").status_code == 404

    r = _follow(http, http.post(f"/api/admin/demo/enter/{people['coach']}"))
    assert r.status_code == 200
    me = http.get("/api/accounts/me").json()
    assert me["is_demo"] is True and me["is_practitioner"] is True
    # Inside the demo the admin surface is gone: this is the coach's account.
    assert http.get("/api/admin/demo").status_code == 403

    listed = http.get("/api/auth/demo/people").json()["people"]
    assert [p["key"] for p in listed if p["current"]] == ["coach"]

    assert http.post(f"/api/auth/demo/switch/{real_id}").status_code == 404
    assert _follow(http, http.post(f"/api/auth/demo/switch/{people['maya']}")).status_code == 200
    assert http.get("/api/accounts/me").json()["email"] == demo_data.MAYA["email"]

    r = _follow(http, http.post("/api/auth/demo/exit")).json()
    assert r == {"ok": True, "restored": True}
    assert http.get("/api/accounts/me").json()["id"] == str(admin_id)

    # From an ordinary session there is nothing to switch or exit.
    assert http.post(f"/api/auth/demo/switch/{people['tom']}").status_code == 409
    assert http.post("/api/auth/demo/exit").status_code == 409

    for aid in (admin_id, real_id):
        db.delete(db.get(Account, aid))
    db.commit()


def test_exit_signs_out_when_the_admin_session_has_ended(db, local_storage) -> None:
    demo.reset_demo(db)
    people = {p["key"]: p["account_id"] for p in demo.people(db)}
    admin = Account(email=f"admin-{uuid4().hex[:10]}@example.test", is_admin=True)
    db.add(admin)
    db.commit()
    admin_session = AuthSession(account_id=admin.id)
    db.add(admin_session)
    db.commit()

    http = _client(admin_session.id)
    assert _follow(http, http.post(f"/api/admin/demo/enter/{people['alex']}")).status_code == 200

    from datetime import UTC, datetime

    admin_session.revoked_at = datetime.now(UTC)
    db.commit()
    r = _follow(http, http.post("/api/auth/demo/exit"))
    assert r.json() == {"ok": True, "restored": False}
    assert http.get("/api/accounts/me").status_code == 401

    db.delete(db.get(Account, admin.id))
    db.commit()
