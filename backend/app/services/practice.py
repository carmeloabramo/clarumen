"""Coach–client links: invitations, client-controlled sharing, the access check.

One rule runs through this module: **the coach is a guest in the client's
workspace.** Every function that changes what a coach can see is driven by
the client (`accept`, `set_scopes`, `revoke_by_client`), and the single
function that answers "may this coach see this?" (`resolve_client_access`)
requires an active link AND the specific scope.

Naming: "practitioner" = the human coach (see models/practitioner_link.py).

Nothing here commits — callers own the transaction, so the state change and
its `auth_events` row land together.
"""
from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.demo_data import DEMO_DOMAIN
from app.models.account import Account
from app.models.practitioner_action import PractitionerAction
from app.models.practitioner_link import SCOPE_COLUMNS, PractitionerLink
from app.services import injection_filter

#: Upper bound on the coach's personal note in an invitation.
MAX_NOTE_CHARS = 500
#: A coach-set action is one concrete next step, not a paragraph.
MAX_ACTION_CHARS = 300
#: The client's word on how an action went.
MAX_ACTION_NOTE_CHARS = 500
#: Open actions per client. "One to three" is the coaching norm; five is the
#: ceiling that still keeps Home a short list and the AI-coach block small.
MAX_OPEN_ACTIONS = 5


class PracticeError(Exception):
    """A request the rules refuse. `code` is stable and goes to the client."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def normalise_email(email: str) -> str:
    return (email or "").strip().lower()


def _now() -> datetime:
    return datetime.now(UTC)


def _clear_scopes(link: PractitionerLink) -> None:
    link.share_profile = False
    link.share_strategy = False
    link.share_search = False


# ── coach side ───────────────────────────────────────────────────────────────


def invite(
    db: Session, practitioner: Account, email: str, note: str | None = None
) -> tuple[PractitionerLink, bool]:
    """Create (or refresh) an invitation. Returns `(link, send_email)`.

    Refuses: inviting yourself; an address already linked; and — the one that
    matters for the invitee — an address that already **declined** this coach.
    A decline is final for that pair, so an invitation cannot be used to
    pester someone who said no.
    """
    email = normalise_email(email)
    if not email or email == normalise_email(practitioner.email):
        raise PracticeError("self_invite", "You can't invite your own address.")
    # Demo mode: a sample coach can only reach sample clients and a real coach
    # can never reach a sample one. Without this a demo coach's invitation
    # would email a real person.
    if bool(practitioner.is_demo) != email.endswith("@" + DEMO_DOMAIN):
        raise PracticeError("demo_boundary", "Demo accounts can only link to demo accounts.")
    note = (note or "").strip()[:MAX_NOTE_CHARS] or None

    # Match on the invited address, and also on the account behind it: a
    # client who changed their email after accepting is still the same client.
    account = db.execute(
        select(Account).where(Account.email == email)
    ).scalar_one_or_none()
    conditions = [PractitionerLink.client_email == email]
    if account is not None:
        conditions.append(PractitionerLink.client_account_id == account.id)
    existing = db.execute(
        select(PractitionerLink)
        .where(
            PractitionerLink.practitioner_account_id == practitioner.id,
            or_(*conditions),
        )
        .order_by(PractitionerLink.invited_at.desc())
    ).scalars().first()

    if existing is None:
        link = PractitionerLink(
            practitioner_account_id=practitioner.id,
            client_email=email,
            status="invited",
            note=note,
        )
        db.add(link)
        db.flush()
        return link, True

    if existing.status == "active":
        raise PracticeError("already_linked", "This person is already one of your clients.")
    if existing.status == "declined":
        raise PracticeError(
            "declined", "This person declined your invitation, so it can't be sent again."
        )
    # invited → resend; revoked → a fresh invitation that needs a fresh yes.
    existing.status = "invited"
    existing.client_account_id = None
    existing.client_email = email
    existing.note = note
    existing.ended_by = None
    existing.revoked_at = None
    existing.removed_at = None
    existing.responded_at = None
    existing.last_viewed_at = None
    existing.invited_at = _now()
    _clear_scopes(existing)
    return existing, True


def roster(db: Session, practitioner_id: UUID) -> list[tuple[PractitionerLink, Account | None]]:
    """The coach's clients, newest invitation first, minus rows they removed.
    Each link comes with the client account when there is one (active links)."""
    rows = db.execute(
        select(PractitionerLink, Account)
        .outerjoin(Account, Account.id == PractitionerLink.client_account_id)
        .where(
            PractitionerLink.practitioner_account_id == practitioner_id,
            PractitionerLink.removed_at.is_(None),
        )
        .order_by(PractitionerLink.invited_at.desc())
    ).all()
    return [(link, account) for link, account in rows]


def remove_by_practitioner(db: Session, practitioner_id: UUID, link_id: UUID) -> PractitionerLink:
    """The coach takes a client off their list. An invitation or active link
    is ended; a declined row is only hidden — it must survive, or removing
    and re-inviting would get around the decline."""
    link = db.get(PractitionerLink, link_id)
    if link is None or link.practitioner_account_id != practitioner_id:
        raise PracticeError("not_found", "Client not found.")
    now = _now()
    if link.status in ("invited", "active"):
        link.status = "revoked"
        link.ended_by = "practitioner"
        link.revoked_at = now
        _clear_scopes(link)
    link.removed_at = now
    return link


def resolve_client_access(
    db: Session, practitioner_id: UUID, link_id: UUID, scope: str | None
) -> PractitionerLink:
    """THE access check for every coach-side read of client data.

    Returns the link only when all of these hold:
      * the link belongs to this coach;
      * it is active (accepted, not revoked) and names a client account;
      * if `scope` is given, the client has that scope switched on.
    Anything else raises `not_found` — deliberately the same answer for
    "no such link", "not yours", "not accepted", "revoked" and "scope off",
    so the response never reveals which.

    `scope` must be one of SCOPE_COLUMNS' keys; an unknown scope is a
    programming error and is refused rather than treated as "no scope".
    """
    if scope is not None and scope not in SCOPE_COLUMNS:
        raise ValueError(f"unknown share scope: {scope!r}")
    link = db.get(PractitionerLink, link_id)
    if (
        link is None
        or link.practitioner_account_id != practitioner_id
        or link.status != "active"
        or link.client_account_id is None
    ):
        raise PracticeError("not_found", "Client not found.")
    if scope is not None and not getattr(link, SCOPE_COLUMNS[scope]):
        raise PracticeError("not_found", "Client not found.")
    return link


# ── client side ──────────────────────────────────────────────────────────────


def links_for_client(db: Session, client: Account) -> list[tuple[PractitionerLink, Account]]:
    """Pending invitations addressed to this account's email, plus the links
    it has accepted. Declined and revoked rows are history, not shown."""
    email = normalise_email(client.email)
    rows = db.execute(
        select(PractitionerLink, Account)
        .join(Account, Account.id == PractitionerLink.practitioner_account_id)
        .where(
            or_(
                (PractitionerLink.status == "active")
                & (PractitionerLink.client_account_id == client.id),
                (PractitionerLink.status == "invited")
                & (PractitionerLink.client_email == email),
            ),
            # A coach cannot be their own client, whatever the email says.
            PractitionerLink.practitioner_account_id != client.id,
        )
        .order_by(PractitionerLink.invited_at.desc())
    ).all()
    return [(link, coach) for link, coach in rows]


def _pending_for(db: Session, client: Account, link_id: UUID) -> PractitionerLink:
    link = db.get(PractitionerLink, link_id)
    if (
        link is None
        or link.status != "invited"
        or link.client_email != normalise_email(client.email)
        or link.practitioner_account_id == client.id
    ):
        raise PracticeError("not_found", "Invitation not found.")
    return link


def _active_for(db: Session, client: Account, link_id: UUID) -> PractitionerLink:
    link = db.get(PractitionerLink, link_id)
    if link is None or link.status != "active" or link.client_account_id != client.id:
        raise PracticeError("not_found", "Not found.")
    return link


def accept(
    db: Session,
    client: Account,
    link_id: UUID,
    *,
    share_profile: bool,
    share_strategy: bool,
    share_search: bool,
) -> PractitionerLink:
    """The client says yes and chooses the scopes. This is the only place a
    link becomes active, and the only place `client_account_id` is set."""
    link = _pending_for(db, client, link_id)
    coach = db.get(Account, link.practitioner_account_id)
    if coach is None or bool(coach.is_demo) != bool(client.is_demo):
        raise PracticeError("not_found", "Invitation not found.")
    link.status = "active"
    link.client_account_id = client.id
    link.share_profile = bool(share_profile)
    link.share_strategy = bool(share_strategy)
    link.share_search = bool(share_search)
    link.responded_at = _now()
    return link


def decline(db: Session, client: Account, link_id: UUID) -> PractitionerLink:
    link = _pending_for(db, client, link_id)
    link.status = "declined"
    link.responded_at = _now()
    _clear_scopes(link)
    return link


def set_scopes(
    db: Session,
    client: Account,
    link_id: UUID,
    *,
    share_profile: bool | None = None,
    share_strategy: bool | None = None,
    share_search: bool | None = None,
) -> PractitionerLink:
    """The client widens or narrows what an active coach can see. `None`
    leaves a scope as it is."""
    link = _active_for(db, client, link_id)
    if share_profile is not None:
        link.share_profile = share_profile
    if share_strategy is not None:
        link.share_strategy = share_strategy
    if share_search is not None:
        link.share_search = share_search
    return link


def revoke_by_client(db: Session, client: Account, link_id: UUID) -> PractitionerLink:
    """The client stops sharing. Takes effect on the coach's next request:
    `resolve_client_access` reads the row every time, nothing is cached."""
    link = _active_for(db, client, link_id)
    link.status = "revoked"
    link.ended_by = "client"
    link.revoked_at = _now()
    _clear_scopes(link)
    return link


# ── coach-set actions ────────────────────────────────────────────────────────


def add_action(
    db: Session, link: PractitionerLink, text: str, due_date: date | None = None
) -> PractitionerAction:
    """The coach sets a next step for the client of an ACTIVE link (the
    caller got `link` from `deps.client_access()`).

    The text is refused, not flagged, if it matches the injection filter:
    this is one person's writing entering another person's AI-coach prompt,
    which is a different risk from a user's own notes. It is enveloped as
    data again where it is rendered (agents/coach.py).
    """
    text = " ".join((text or "").split())[:MAX_ACTION_CHARS]
    if not text:
        raise PracticeError("empty_action", "Write the action first.")
    if injection_filter.scan(text):
        raise PracticeError(
            "action_rejected",
            "That wording can't be saved. Describe the next step in plain terms.",
        )
    open_count = len(
        db.execute(
            select(PractitionerAction.id).where(
                PractitionerAction.link_id == link.id,
                PractitionerAction.status == "open",
            )
        ).all()
    )
    if open_count >= MAX_OPEN_ACTIONS:
        raise PracticeError(
            "too_many_actions",
            f"A client can have at most {MAX_OPEN_ACTIONS} open actions. "
            "Remove one or wait until some are done.",
        )
    action = PractitionerAction(
        link_id=link.id,
        practitioner_account_id=link.practitioner_account_id,
        client_account_id=link.client_account_id,
        text=text,
        due_date=due_date,
        status="open",
    )
    db.add(action)
    db.flush()
    return action


def actions_for_link(db: Session, link: PractitionerLink) -> list[PractitionerAction]:
    """Everything the coach has set on this link, open first, newest first."""
    rows = db.execute(
        select(PractitionerAction).where(PractitionerAction.link_id == link.id)
    ).scalars().all()
    return sorted(rows, key=lambda a: (a.status != "open", -a.created_at.timestamp()))


def withdraw_action(db: Session, link: PractitionerLink, action_id: UUID) -> None:
    """The coach takes back an action they set. Only an OPEN one: a resolved
    action carries the client's answer, which is not the coach's to delete."""
    action = db.get(PractitionerAction, action_id)
    if action is None or action.link_id != link.id:
        raise PracticeError("not_found", "Action not found.")
    if action.status != "open":
        raise PracticeError("action_resolved", "This action has already been answered.")
    db.delete(action)


def open_actions_for_client(
    db: Session, client_id: UUID
) -> list[tuple[PractitionerAction, Account]]:
    """Open actions from the client's CURRENT coaches, oldest first, each
    with the coach who set it. Actions on a link that has since ended are not
    returned: a coach who is no longer in the workspace has no say in it."""
    rows = db.execute(
        select(PractitionerAction, Account)
        .join(PractitionerLink, PractitionerLink.id == PractitionerAction.link_id)
        .join(Account, Account.id == PractitionerAction.practitioner_account_id)
        .where(
            PractitionerAction.client_account_id == client_id,
            PractitionerAction.status == "open",
            PractitionerLink.status == "active",
            PractitionerLink.client_account_id == client_id,
        )
        .order_by(PractitionerAction.created_at.asc())
    ).all()
    return [(action, coach) for action, coach in rows]


def resolve_action(
    db: Session, client: Account, action_id: UUID, status: str, note: str | None = None
) -> PractitionerAction:
    """The client answers an action: done, or dropped. Only the client it was
    set for, only while it is open, and only on a link that is still active."""
    if status not in ("done", "dropped"):
        raise ValueError(f"unknown resolution: {status!r}")
    action = db.get(PractitionerAction, action_id)
    if action is None or action.client_account_id != client.id or action.status != "open":
        raise PracticeError("not_found", "Action not found.")
    link = db.get(PractitionerLink, action.link_id)
    if link is None or link.status != "active":
        raise PracticeError("not_found", "Action not found.")
    action.status = status
    action.client_note = (note or "").strip()[:MAX_ACTION_NOTE_CHARS] or None
    action.resolved_at = _now()
    return action


# ── signup gate + erasure ────────────────────────────────────────────────────


def has_pending_invite(db: Session, email: str) -> bool:
    """True when a current coach has an open invitation for this address.

    Used by /auth/request so a coach's client can create an account while
    sign-ups are invite-only. Safe as a gate because the magic link still
    goes to that mailbox — an invitation lets the owner of the address sign
    up, it does not let anyone else in — and because only an account an
    admin marked as a coach can create one.
    """
    email = normalise_email(email)
    if not email:
        return False
    return (
        db.execute(
            select(PractitionerLink.id)
            .join(Account, Account.id == PractitionerLink.practitioner_account_id)
            .where(
                PractitionerLink.client_email == email,
                PractitionerLink.status == "invited",
                Account.is_practitioner.is_(True),
                Account.subscription_status == "active",
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def purge_for_email(db: Session, email: str) -> int:
    """GDPR Art. 17 companion to the FK cascade. Links tied to an account go
    with it (both FKs are ON DELETE CASCADE); a row that is still only an
    invitation carries the person's email and no FK, so the cascade cannot
    reach it. Called from both account-delete paths, like the
    `access_requests` purge next to it."""
    email = normalise_email(email)
    if not email:
        return 0
    return (
        db.execute(
            delete(PractitionerLink).where(
                PractitionerLink.client_email == email,
                # Only invitation rows. A link bound to an account goes with
                # that account via the FK cascade; matching it by email here
                # could delete another person's link if they later changed
                # address and this one was reused.
                PractitionerLink.client_account_id.is_(None),
            )
        ).rowcount
        or 0
    )
