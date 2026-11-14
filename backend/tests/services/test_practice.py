"""Behaviour of the coach–client link (services/practice.py).

The rule under test: the coach is a guest in the client's workspace. A link
grants nothing until the client accepts, grants only the scopes the client
chose, and stops granting when the client revokes — and `resolve_client_access`
is the one function that decides.

Runs on an in-memory SQLite database holding just the three tables involved
(the models' Postgres UUID type degrades cleanly). The database-level
guarantees — FK cascade, CHECK constraints — are covered against real
Postgres in tests/integration/test_practice_pg.py.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.invite_code import InviteCode
from app.models.practitioner_link import SCOPE_COLUMNS, PractitionerLink
from app.services import practice
from app.services.practice import PracticeError


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    for table in (InviteCode.__table__, Account.__table__, PractitionerLink.__table__):
        table.create(engine)
    with Session(engine) as session:
        yield session


def _account(db: Session, email: str, **kw) -> Account:
    a = Account(email=email, **kw)
    db.add(a)
    db.commit()
    return a


@pytest.fixture
def coach(db) -> Account:
    return _account(db, "coach@example.test", is_practitioner=True, first_name="Cora")


@pytest.fixture
def client(db) -> Account:
    return _account(db, "client@example.test")


def _active_link(db, coach, client, **scopes) -> PractitionerLink:
    link, _ = practice.invite(db, coach, client.email)
    db.commit()
    flags = {"share_profile": False, "share_strategy": False, "share_search": False, **scopes}
    practice.accept(db, client, link.id, **flags)
    db.commit()
    return link


def _denied(db, coach_id, link_id, scope) -> bool:
    try:
        practice.resolve_client_access(db, coach_id, link_id, scope)
    except PracticeError as e:
        assert e.code == "not_found"
        return True
    return False


# ── an invitation grants nothing ─────────────────────────────────────────────


class TestInvitation:
    def test_invite_creates_a_pending_link_with_everything_off(self, db, coach) -> None:
        link, send = practice.invite(db, coach, "  New.Person@Example.TEST ", "  hello  ")
        assert send is True
        assert link.status == "invited"
        assert link.client_email == "new.person@example.test"
        assert link.client_account_id is None
        assert link.note == "hello"
        assert (link.share_profile, link.share_strategy, link.share_search) == (False,) * 3

    def test_a_pending_invitation_gives_the_coach_no_access(self, db, coach, client) -> None:
        link, _ = practice.invite(db, coach, client.email)
        db.commit()
        for scope in (None, *SCOPE_COLUMNS):
            assert _denied(db, coach.id, link.id, scope)

    def test_cannot_invite_yourself(self, db, coach) -> None:
        with pytest.raises(PracticeError) as exc:
            practice.invite(db, coach, "COACH@example.test")
        assert exc.value.code == "self_invite"

    def test_reinviting_a_pending_address_reuses_the_row(self, db, coach) -> None:
        first, _ = practice.invite(db, coach, "p@example.test", "one")
        db.commit()
        second, send = practice.invite(db, coach, "p@example.test", "two")
        assert second.id == first.id and send is True and second.note == "two"

    def test_an_active_client_cannot_be_invited_again(self, db, coach, client) -> None:
        _active_link(db, coach, client)
        with pytest.raises(PracticeError) as exc:
            practice.invite(db, coach, client.email)
        assert exc.value.code == "already_linked"

    def test_an_active_client_is_recognised_after_changing_email(self, db, coach, client) -> None:
        _active_link(db, coach, client)
        client.email = "renamed@example.test"
        db.commit()
        with pytest.raises(PracticeError) as exc:
            practice.invite(db, coach, "renamed@example.test")
        assert exc.value.code == "already_linked"

    def test_the_note_is_capped(self, db, coach) -> None:
        link, _ = practice.invite(db, coach, "p@example.test", "x" * 5000)
        assert len(link.note) == practice.MAX_NOTE_CHARS


# ── only the client turns access on, and only what they chose ───────────────


class TestAcceptance:
    def test_accept_activates_with_exactly_the_chosen_scopes(self, db, coach, client) -> None:
        link = _active_link(db, coach, client, share_strategy=True)
        assert link.status == "active"
        assert link.client_account_id == client.id
        assert practice.resolve_client_access(db, coach.id, link.id, "strategy") is link
        assert practice.resolve_client_access(db, coach.id, link.id, None) is link
        assert _denied(db, coach.id, link.id, "profile")
        assert _denied(db, coach.id, link.id, "search")

    def test_accepting_with_everything_off_shares_nothing(self, db, coach, client) -> None:
        link = _active_link(db, coach, client)
        for scope in SCOPE_COLUMNS:
            assert _denied(db, coach.id, link.id, scope)

    def test_only_the_invited_address_can_accept(self, db, coach, client) -> None:
        link, _ = practice.invite(db, coach, client.email)
        db.commit()
        stranger = _account(db, "stranger@example.test")
        with pytest.raises(PracticeError):
            practice.accept(
                db, stranger, link.id,
                share_profile=True, share_strategy=True, share_search=True,
            )
        assert link.status == "invited" and link.client_account_id is None

    def test_the_coach_cannot_accept_their_own_invitation(self, db, coach, client) -> None:
        link, _ = practice.invite(db, coach, client.email)
        db.commit()
        with pytest.raises(PracticeError):
            practice.accept(
                db, coach, link.id,
                share_profile=True, share_strategy=True, share_search=True,
            )

    def test_an_invitation_cannot_be_accepted_twice(self, db, coach, client) -> None:
        link = _active_link(db, coach, client)
        with pytest.raises(PracticeError):
            practice.accept(
                db, client, link.id,
                share_profile=True, share_strategy=True, share_search=True,
            )

    def test_the_client_can_widen_and_narrow(self, db, coach, client) -> None:
        link = _active_link(db, coach, client, share_profile=True)
        practice.set_scopes(db, client, link.id, share_search=True, share_profile=False)
        db.commit()
        assert _denied(db, coach.id, link.id, "profile")
        assert not _denied(db, coach.id, link.id, "search")

    def test_nobody_else_can_change_the_scopes(self, db, coach, client) -> None:
        link = _active_link(db, coach, client)
        for outsider in (coach, _account(db, "stranger@example.test")):
            with pytest.raises(PracticeError):
                practice.set_scopes(db, outsider, link.id, share_profile=True)
        assert link.share_profile is False


# ── a no is final; a stop is immediate ───────────────────────────────────────


class TestDeclineAndRevoke:
    def test_a_declined_invitation_cannot_be_resent(self, db, coach, client) -> None:
        link, _ = practice.invite(db, coach, client.email)
        db.commit()
        practice.decline(db, client, link.id)
        db.commit()
        with pytest.raises(PracticeError) as exc:
            practice.invite(db, coach, client.email)
        assert exc.value.code == "declined"

    def test_removing_a_declined_row_does_not_get_around_the_decline(
        self, db, coach, client
    ) -> None:
        link, _ = practice.invite(db, coach, client.email)
        db.commit()
        practice.decline(db, client, link.id)
        practice.remove_by_practitioner(db, coach.id, link.id)
        db.commit()
        assert link.status == "declined"
        assert practice.roster(db, coach.id) == []
        with pytest.raises(PracticeError) as exc:
            practice.invite(db, coach, client.email)
        assert exc.value.code == "declined"

    def test_revoking_cuts_access_at_once_and_clears_the_scopes(self, db, coach, client) -> None:
        link = _active_link(
            db, coach, client, share_profile=True, share_strategy=True, share_search=True
        )
        practice.revoke_by_client(db, client, link.id)
        db.commit()
        assert link.status == "revoked" and link.ended_by == "client"
        assert (link.share_profile, link.share_strategy, link.share_search) == (False,) * 3
        for scope in (None, *SCOPE_COLUMNS):
            assert _denied(db, coach.id, link.id, scope)

    def test_reinviting_after_a_revocation_needs_a_fresh_yes(self, db, coach, client) -> None:
        link = _active_link(db, coach, client, share_profile=True)
        practice.revoke_by_client(db, client, link.id)
        db.commit()
        again, _ = practice.invite(db, coach, client.email)
        db.commit()
        assert again.id == link.id and again.status == "invited"
        assert again.client_account_id is None
        assert _denied(db, coach.id, again.id, "profile")

    def test_the_coach_removing_a_client_ends_access(self, db, coach, client) -> None:
        link = _active_link(db, coach, client, share_profile=True)
        practice.remove_by_practitioner(db, coach.id, link.id)
        db.commit()
        assert link.status == "revoked" and link.ended_by == "practitioner"
        assert _denied(db, coach.id, link.id, "profile")
        assert practice.links_for_client(db, client) == []

    def test_a_coach_cannot_remove_another_coachs_client(self, db, coach, client) -> None:
        link = _active_link(db, coach, client)
        other = _account(db, "other-coach@example.test", is_practitioner=True)
        with pytest.raises(PracticeError):
            practice.remove_by_practitioner(db, other.id, link.id)
        assert link.status == "active"


# ── the access check ─────────────────────────────────────────────────────────


class TestResolveClientAccess:
    def test_another_coach_gets_nothing(self, db, coach, client) -> None:
        link = _active_link(
            db, coach, client, share_profile=True, share_strategy=True, share_search=True
        )
        other = _account(db, "other-coach@example.test", is_practitioner=True)
        for scope in (None, *SCOPE_COLUMNS):
            assert _denied(db, other.id, link.id, scope)

    def test_an_unknown_link_is_the_same_answer(self, db, coach) -> None:
        assert _denied(db, coach.id, uuid4(), "profile")

    def test_an_unknown_scope_is_refused_not_treated_as_no_scope(self, db, coach, client) -> None:
        link = _active_link(
            db, coach, client, share_profile=True, share_strategy=True, share_search=True
        )
        for bad in ("transcripts", "share_profile", "id", ""):
            with pytest.raises(ValueError):
                practice.resolve_client_access(db, coach.id, link.id, bad)

    def test_the_scope_set_is_exactly_three(self) -> None:
        """Transcripts, memory, mood, reflections and personality answers
        have no scope. Adding one is a product and legal decision, not a
        refactor — this test is the speed bump."""
        assert SCOPE_COLUMNS == {
            "profile": "share_profile",
            "strategy": "share_strategy",
            "search": "share_search",
        }
        share_cols = {c.name for c in PractitionerLink.__table__.columns if "share" in c.name}
        assert share_cols == set(SCOPE_COLUMNS.values())


# ── what each side sees ──────────────────────────────────────────────────────


class TestListings:
    def test_the_client_sees_pending_and_active_only(self, db, coach, client) -> None:
        link, _ = practice.invite(db, coach, client.email)
        db.commit()
        assert [lk.id for lk, _c in practice.links_for_client(db, client)] == [link.id]
        practice.decline(db, client, link.id)
        db.commit()
        assert practice.links_for_client(db, client) == []

    def test_an_invitation_for_another_address_is_invisible(self, db, coach, client) -> None:
        practice.invite(db, coach, "someone-else@example.test")
        db.commit()
        assert practice.links_for_client(db, client) == []

    def test_the_roster_returns_the_client_account_only_when_linked(
        self, db, coach, client
    ) -> None:
        practice.invite(db, coach, "pending@example.test")
        _active_link(db, coach, client)
        by_email = {lk.client_email: acct for lk, acct in practice.roster(db, coach.id)}
        assert by_email["pending@example.test"] is None
        assert by_email[client.email].id == client.id


# ── signup gate + erasure ────────────────────────────────────────────────────


class TestSignupGateAndErasure:
    def test_a_pending_invitation_opens_the_signup_gate(self, db, coach) -> None:
        assert practice.has_pending_invite(db, "new@example.test") is False
        practice.invite(db, coach, "new@example.test")
        db.commit()
        assert practice.has_pending_invite(db, " NEW@example.test ") is True

    def test_only_a_current_coach_in_good_standing_opens_it(self, db, coach) -> None:
        practice.invite(db, coach, "new@example.test")
        db.commit()
        coach.is_practitioner = False
        db.commit()
        assert practice.has_pending_invite(db, "new@example.test") is False
        coach.is_practitioner = True
        coach.subscription_status = "inactive"
        db.commit()
        assert practice.has_pending_invite(db, "new@example.test") is False

    def test_a_declined_or_accepted_invitation_does_not_open_it(self, db, coach, client) -> None:
        link, _ = practice.invite(db, coach, client.email)
        db.commit()
        practice.decline(db, client, link.id)
        db.commit()
        assert practice.has_pending_invite(db, client.email) is False

    def test_erasure_purges_invitations_addressed_by_email(self, db, coach) -> None:
        practice.invite(db, coach, "gone@example.test")
        practice.invite(db, coach, "stays@example.test")
        db.commit()
        assert practice.purge_for_email(db, "GONE@example.test") == 1
        db.commit()
        assert [lk.client_email for lk, _a in practice.roster(db, coach.id)] == [
            "stays@example.test"
        ]
