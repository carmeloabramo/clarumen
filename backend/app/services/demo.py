"""Demo mode: sample accounts the owner can open while presenting.

There is no staging environment, so the sample people live in production.
This module owns everything that makes that safe:

  * **Reset** (`reset_demo`) deletes every `is_demo` account and recreates the
    cast in `app/demo_data` — no model calls, so it is free, instant and the
    same every time. Coach links and actions are created through the real
    `services/practice.py` functions, so the demo cannot drift from the rules
    real users get.
  * **Entering** (`enter`) is only possible from an admin session and only
    INTO an `is_demo` account. It is therefore not the "impersonate a user"
    feature the roadmap deferred: it can never open a real account.
  * **Switching / exiting** work only inside a session that was opened by
    `enter` (it carries `demo_parent_session_id`). Exit returns to the admin
    session if it is still valid, otherwise signs out.

The fences elsewhere, all keyed on `Account.is_demo` or the demo domain:
  mailer `_deliver` (sends nothing to the demo domain), `analytics.track`
  (records nothing), `budget.check` (a small daily cap), the admin account
  list (hidden), `practice.invite` / `accept` (no demo↔real link), and the
  email-change and self-delete endpoints (refused). Demo addresses are on a
  `.invalid` domain, which email validation refuses everywhere, so nobody can
  request a sign-in link for one.
"""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import demo_data
from app.models.account import Account
from app.models.achievement import Achievement
from app.models.auth_session import AuthSession
from app.models.career_role import CareerRole
from app.models.job import Job
from app.models.strategy import CareerBaseDoc, CareerBrief, MasterCV, PositioningDoc
from app.services import practice
from app.services.seed import seed_account_defaults
from app.services.storage import get_storage

log = logging.getLogger(__name__)

DEMO_DOMAIN = demo_data.DEMO_DOMAIN
#: Daily model spend ceiling for each demo account, in cents. The AI features
#: stay live in a demo so they can be shown for real; this keeps a forgotten
#: open tab from becoming a bill.
DEMO_DAILY_BUDGET_CENTS = 300
#: Same idle rule as ordinary sessions (api/deps.py::_IDLE_TIMEOUT).
_PARENT_IDLE_TIMEOUT = timedelta(days=14)


class DemoError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def is_demo_address(email: str | None) -> bool:
    return (email or "").strip().lower().endswith("@" + DEMO_DOMAIN)


# ── reset ────────────────────────────────────────────────────────────────────


def _now() -> datetime:
    return datetime.now(UTC)


def _ago(days: int) -> datetime:
    return _now() - timedelta(days=days)


def _naive_ago(days: int) -> datetime:
    """For the TIMESTAMP WITHOUT TIME ZONE columns on `jobs`."""
    return _ago(days).replace(tzinfo=None)


def _wipe(db: Session) -> int:
    # The flag OR the domain: a row on the demo domain is a sample whatever
    # its flag says (a real user cannot hold one — email validation refuses
    # `.invalid` addresses), and matching on both keeps a reset from failing
    # on a unique-email clash with a sample row that lost its flag.
    rows = db.execute(
        select(Account).where(
            or_(Account.is_demo.is_(True), Account.email.like(f"%@{DEMO_DOMAIN}"))
        )
    ).scalars().all()
    for account in rows:
        db.delete(account)  # every account FK cascades
    db.commit()
    storage = get_storage()
    for account in rows:
        try:
            storage.delete_prefix(f"{account.id}/")
        except Exception:
            log.warning("demo reset: could not clear storage for %s", account.id, exc_info=True)
    return len(rows)


def _create_account(db: Session, person: dict, **extra) -> Account:
    now = _now()
    account = Account(
        email=person["email"],
        first_name=person["first_name"],
        last_name=person["last_name"],
        name=f"{person['first_name']} {person['last_name']}",
        is_demo=True,
        # Full entitlements, never billed; Stripe checkout refuses comp accounts.
        billing_exempt=True,
        # So the AI coach can be shown live without a consent screen mid-demo.
        coach_consent_at=now,
        first_verified_at=now,
        interface_language="en",
        cv_language="en",
        **extra,
    )
    db.add(account)
    db.commit()
    seed_account_defaults(db, account.id)  # the same library a real signup gets
    return account


def _fill_workspace(db: Session, account: Account, person: dict) -> None:
    aid = account.id
    if person.get("career_base"):
        doc = db.execute(
            select(CareerBaseDoc).where(CareerBaseDoc.account_id == aid)
        ).scalar_one()
        doc.content_md = person["career_base"]

    roles: list[CareerRole] = []
    for r in person.get("roles", []):
        role = CareerRole(
            account_id=aid, company=r["company"], title=r["title"],
            start_date=date(*r["start"], 1),
            end_date=date(*r["end"], 1) if r.get("end") else None,
            location=r.get("location"), summary=r.get("summary"),
            summary_bullets=list(r.get("bullets") or []),
        )
        db.add(role)
        roles.append(role)
    db.flush()

    for a in person.get("achievements", []):
        db.add(Achievement(
            account_id=aid,
            role_id=roles[a["role"]].id if a.get("role") is not None else None,
            title=a["title"], context=a.get("context"), metric=a.get("metric"),
            skills=list(a.get("skills") or []),
            created_at=_ago(a.get("days_ago", 30)),
        ))

    if person.get("positioning"):
        doc = db.execute(
            select(PositioningDoc).where(PositioningDoc.account_id == aid)
        ).scalar_one()
        doc.content_md = person["positioning"]
    if person.get("career_brief"):
        db.add(CareerBrief(
            account_id=aid, content_md=person["career_brief"], composed_at=_ago(3),
        ))
    if person.get("master_cv"):
        slot, title, content = person["master_cv"]
        cv = db.execute(
            select(MasterCV).where(MasterCV.account_id == aid, MasterCV.variant == slot)
        ).scalar_one()
        cv.title, cv.content_md, cv.composed_at = title, content, _ago(4)

    for j in person.get("jobs", []):
        outcome = j.get("outcome")
        db.add(Job(
            account_id=aid, title=j["title"], company=j["company"], location="Remote",
            raw_text=(
                f"{j['title']} at {j['company']}. Sample job advert for demo mode: "
                "run the fit assessment to see it work on this text."
            ),
            status=j["status"],
            # Never assessed: the presenter can run the assessment live.
            assessment_status="idle",
            tailored_cv_md=j.get("cv") or "",
            cover_letter_md=j.get("letter"),
            applied_at=(
                _naive_ago(j["applied_days_ago"]) if j.get("applied_days_ago") else None
            ),
            outcome_reason=outcome[0] if outcome else None,
            pass_driver=outcome[1] if outcome else None,
            outcome_recorded_at=_naive_ago(outcome[2]) if outcome else None,
        ))
    db.commit()


def _link(db: Session, coach: Account, client: Account, person: dict) -> None:
    link, _ = practice.invite(db, coach, client.email)
    db.commit()
    practice.accept(db, client, link.id, **person["share"])
    reviewed = person.get("coach_reviewed_days_ago")
    link.responded_at = _ago((reviewed or 0) + 10)
    link.last_viewed_at = _ago(reviewed) if reviewed is not None else None
    db.commit()

    today = _now().date()
    for text, due_in, resolution in person.get("actions", []):
        due = today + timedelta(days=due_in) if due_in is not None else None
        action = practice.add_action(db, link, text, due)
        action.created_at = _ago((reviewed or 0) + 1)
        db.commit()
        if resolution:
            status, note = resolution
            practice.resolve_action(db, client, action.id, status, note)
            action.resolved_at = _ago(1)
            db.commit()


def reset_demo(db: Session) -> dict:
    """Delete every demo account and recreate the cast. Idempotent."""
    removed = _wipe(db)
    coach = _create_account(db, demo_data.COACH, is_practitioner=True)
    accounts = {"coach": coach}
    for person in (*demo_data.CLIENTS, demo_data.ALEX):
        account = _create_account(db, person)
        _fill_workspace(db, account, person)
        accounts[person["key"]] = account
    for person in demo_data.CLIENTS:
        _link(db, coach, accounts[person["key"]], person)
    log.info("demo reset: removed %d, created %d accounts", removed, len(accounts))
    return {"removed": removed, "created": len(accounts)}


def people(db: Session) -> list[dict]:
    """The cast as it currently exists, in a fixed order, for the admin page
    and the in-demo switcher. Empty before the first reset."""
    by_email = {
        a.email: a
        for a in db.execute(select(Account).where(Account.is_demo.is_(True))).scalars()
    }
    out = []
    for person in demo_data.PEOPLE:
        account = by_email.get(person["email"])
        if account is not None:
            out.append({"account_id": account.id, "key": person["key"], "label": person["label"]})
    return out


# ── sessions ─────────────────────────────────────────────────────────────────


def _demo_account(db: Session, account_id: UUID) -> Account:
    account = db.get(Account, account_id)
    if account is None or not account.is_demo:
        # Same answer for "no such account" and "a real account": this path
        # must never be a way to learn about, or open, a real account.
        raise DemoError("not_a_demo_account", "That is not a demo account.")
    return account


def enter(
    db: Session, admin_session: AuthSession, account_id: UUID,
    *, ua: str | None, ip: str | None,
) -> AuthSession:
    """Open a demo account from an admin session. The caller has already
    checked the admin (and their step-up); this checks the target."""
    if admin_session.demo_parent_session_id is not None:
        raise DemoError("already_in_demo", "Exit the demo first.")
    target = _demo_account(db, account_id)
    session = AuthSession(
        account_id=target.id, ua=ua, ip=ip, demo_parent_session_id=admin_session.id,
    )
    db.add(session)
    db.flush()
    return session


def _require_demo_session(db: Session, current: AuthSession) -> None:
    account = db.get(Account, current.account_id)
    if current.demo_parent_session_id is None or account is None or not account.is_demo:
        raise DemoError("not_in_demo", "This is not a demo session.")


def switch(
    db: Session, current: AuthSession, account_id: UUID,
    *, ua: str | None, ip: str | None,
) -> AuthSession:
    """Move from one sample person to another without going back to admin."""
    _require_demo_session(db, current)
    target = _demo_account(db, account_id)
    current.revoked_at = _now()
    session = AuthSession(
        account_id=target.id, ua=ua, ip=ip,
        demo_parent_session_id=current.demo_parent_session_id,
    )
    db.add(session)
    db.flush()
    return session


def exit_demo(db: Session, current: AuthSession) -> AuthSession | None:
    """End the demo session. Returns the admin session to restore, or None
    when it has since been revoked or gone idle (the caller signs out)."""
    _require_demo_session(db, current)
    now = _now()
    current.revoked_at = now
    parent = db.get(AuthSession, current.demo_parent_session_id)
    if parent is None or parent.revoked_at is not None:
        return None
    last_seen = parent.last_seen_at
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=UTC)
    if now - last_seen > _PARENT_IDLE_TIMEOUT:
        return None
    return parent


def in_demo_session(db: Session, current: AuthSession) -> bool:
    try:
        _require_demo_session(db, current)
    except DemoError:
        return False
    return True
