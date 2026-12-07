"""Demo mode fences (services/demo.py and the checks it relies on elsewhere).

Sample accounts live in production, so every way they could touch a real
person or a real number is fenced. These tests pin each fence; the full reset
and the session flow run against real Postgres in
tests/integration/test_demo_pg.py.
"""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from pydantic import BaseModel, EmailStr, ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import demo_data
from app.models.account import Account
from app.models.invite_code import InviteCode
from app.models.practitioner_link import PractitionerLink
from app.services import budget, demo, mailer, practice
from app.services.practice import PracticeError

_BACKEND = Path(__file__).resolve().parents[2]


# ── addresses ────────────────────────────────────────────────────────────────


class _Email(BaseModel):
    email: EmailStr


@pytest.mark.parametrize("person", demo_data.PEOPLE, ids=lambda p: p["key"])
def test_demo_addresses_are_refused_by_email_validation(person) -> None:
    """Every request that takes an email (magic link, email change, coach
    invite) validates it as EmailStr — so nobody can request a sign-in link
    for, or redirect mail to, a demo address."""
    assert person["email"].endswith("@" + demo.DEMO_DOMAIN)
    with pytest.raises(ValidationError):
        _Email(email=person["email"])


def test_demo_domain_is_a_reserved_tld() -> None:
    assert demo.DEMO_DOMAIN.endswith(".invalid")  # RFC 2606: never resolves


# ── mail ─────────────────────────────────────────────────────────────────────


def test_nothing_is_sent_to_a_demo_address(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(mailer, "_ses_client", lambda: calls.append(1))
    mailer._deliver(demo_data.addr("x"), "s", "<p>h</p>", "t", what="test")
    mailer._deliver(demo_data.addr("x").upper(), "s", "<p>h</p>", "t", what="test")
    assert calls == []


# ── coach links ──────────────────────────────────────────────────────────────


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    for table in (InviteCode.__table__, Account.__table__, PractitionerLink.__table__):
        table.create(engine)
    with Session(engine) as session:
        yield session


def _acct(db, email, **kw) -> Account:
    a = Account(email=email, **kw)
    db.add(a)
    db.commit()
    return a


def test_a_demo_coach_cannot_invite_a_real_address(db) -> None:
    coach = _acct(db, demo_data.addr("coach"), is_practitioner=True, is_demo=True)
    with pytest.raises(PracticeError) as exc:
        practice.invite(db, coach, "real.person@example.com")
    assert exc.value.code == "demo_boundary"


def test_a_real_coach_cannot_invite_a_demo_address(db) -> None:
    coach = _acct(db, "coach@example.com", is_practitioner=True)
    with pytest.raises(PracticeError) as exc:
        practice.invite(db, coach, demo_data.addr("maya"))
    assert exc.value.code == "demo_boundary"


def test_demo_to_demo_works(db) -> None:
    coach = _acct(db, demo_data.addr("coach"), is_practitioner=True, is_demo=True)
    client = _acct(db, demo_data.addr("maya"), is_demo=True)
    link, _ = practice.invite(db, coach, client.email)
    db.commit()
    practice.accept(db, client, link.id, share_profile=True, share_strategy=False,
                    share_search=False)
    assert link.status == "active"


def test_a_cross_boundary_invitation_cannot_be_accepted(db) -> None:
    """Belt and braces: even a row that got past `invite` (written by hand,
    say) cannot be accepted across the boundary."""
    coach = _acct(db, demo_data.addr("coach"), is_practitioner=True, is_demo=True)
    real = _acct(db, "real@example.com")
    link = PractitionerLink(practitioner_account_id=coach.id, client_email=real.email)
    db.add(link)
    db.commit()
    with pytest.raises(PracticeError):
        practice.accept(db, real, link.id, share_profile=True, share_strategy=True,
                        share_search=True)
    assert link.status == "invited"


# ── budget ───────────────────────────────────────────────────────────────────


# Fakes are non-free accounts so the tier-aware free cap (0282) is not
# consulted; this file tests the demo fence only (free cap: test_budget.py).
def _budget_acct(*, demo: bool) -> NS:
    return NS(is_demo=demo, billing_exempt=False, plan_tier="pro")


class _BudgetDb:
    def __init__(self, account, spent):
        self._account, self._spent = account, spent

    def get(self, _model, _id):
        return self._account

    def execute(self, _stmt):
        return NS(scalar=lambda: self._spent)


@pytest.fixture
def _allowance_off(monkeypatch):
    """The paid allowance (0283) is off: these fakes predate it."""
    monkeypatch.setattr(budget, "_load_allowance", lambda db: 0)


@pytest.mark.usefixtures("_allowance_off")
def test_demo_accounts_get_a_small_daily_cap_even_when_none_is_configured(monkeypatch) -> None:
    from app.agents import BudgetExceeded

    monkeypatch.setattr(budget, "_load_config", lambda db: (0, 0))
    demo_acct = _budget_acct(demo=True)
    budget.check(_BudgetDb(demo_acct, demo.DEMO_DAILY_BUDGET_CENTS - 1), uuid4())
    with pytest.raises(BudgetExceeded):
        budget.check(_BudgetDb(demo_acct, demo.DEMO_DAILY_BUDGET_CENTS), uuid4())
    # A real account with no caps configured is unaffected.
    budget.check(_BudgetDb(_budget_acct(demo=False), 10_000_000), uuid4())


@pytest.mark.usefixtures("_allowance_off")
def test_a_configured_cap_below_the_demo_cap_still_wins(monkeypatch) -> None:
    from app.agents import BudgetExceeded

    monkeypatch.setattr(budget, "_load_config", lambda db: (0, 50))
    with pytest.raises(BudgetExceeded):
        budget.check(_BudgetDb(_budget_acct(demo=True), 50), uuid4())


# ── analytics ────────────────────────────────────────────────────────────────


def test_analytics_records_nothing_for_a_demo_account(monkeypatch) -> None:
    from app.services import analytics

    added = []

    class _S:
        def get(self, _m, _id):
            return _budget_acct(demo=True)

        def add(self, obj):
            added.append(obj)

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr("app.db.SessionLocal", lambda: _S())
    analytics.track("signup", account_id=uuid4())
    assert added == []


# ── wiring ───────────────────────────────────────────────────────────────────


def _fn(path: str, name: str) -> ast.FunctionDef:
    tree = ast.parse((_BACKEND / path).read_text(encoding="utf-8"))
    return next(
        n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name
    )


def _deps(fn: ast.FunctionDef) -> set[str]:
    out = set()
    for d in [*fn.args.defaults, *fn.args.kw_defaults]:
        if isinstance(d, ast.Call) and getattr(d.func, "id", "") == "Depends" and d.args:
            a = d.args[0]
            out.add(a.id if isinstance(a, ast.Name) else getattr(a.func, "id", ""))
    return out


@pytest.mark.parametrize("name", ["reset", "enter"])
def test_admin_writes_require_a_recent_admin(name: str) -> None:
    assert "require_recent_admin" in _deps(_fn("app/api/demo.py", name))


def test_enter_refuses_a_real_account() -> None:
    """The one property that makes demo mode not an impersonation feature."""
    real = NS(id=uuid4(), is_demo=False)

    class _D:
        def get(self, _m, _id):
            return real

    with pytest.raises(demo.DemoError) as exc:
        demo.enter(_D(), NS(id=uuid4(), demo_parent_session_id=None), real.id, ua=None, ip=None)
    assert exc.value.code == "not_a_demo_account"


def test_switch_and_exit_refuse_an_ordinary_session() -> None:
    admin_session = NS(account_id=uuid4(), demo_parent_session_id=None)

    class _D:
        def get(self, _m, _id):
            return _budget_acct(demo=False)

    with pytest.raises(demo.DemoError):
        demo.switch(_D(), admin_session, uuid4(), ua=None, ip=None)
    with pytest.raises(demo.DemoError):
        demo.exit_demo(_D(), admin_session)


def test_outward_account_changes_are_refused_for_demo_accounts() -> None:
    for path, name in (
        ("app/api/auth.py", "request_email_change"),
        ("app/api/accounts.py", "delete_account"),
    ):
        src = ast.unparse(_fn(path, name))
        assert "is_demo" in src and "demo_account" in src, f"{path}::{name}"


def test_admin_account_list_hides_demo_accounts() -> None:
    assert "is_demo.is_(False)" in ast.unparse(_fn("app/api/admin.py", "list_accounts"))
