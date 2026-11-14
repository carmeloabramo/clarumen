"""Human-coach surface: a coach's client roster and a client's sharing controls.

Two routers, one module, because they are two views of the same rows:

* ``router`` (``/practice/…``) — the coach. Gated by ``require_practitioner``.
* ``client_router`` (``/accounts/me/coaches/…``) — the client. Any account.

"Practitioner" in code = the human coach; ``/coach/…`` is the AI coach.

What a coach can *read* about a client is not in this file. Every such
endpoint must take its client from ``deps.client_access(scope)`` — the
roster below exposes only the link itself (email, status, which scopes are
on), never client content.
"""
from __future__ import annotations

import logging
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.auth import _emit_auth_event
from app.api.deps import current_account, require_practitioner
from app.config import settings
from app.db import get_db
from app.models.account import Account
from app.models.practitioner_link import PractitionerLink
from app.services import mailer, practice, rate_limit

log = logging.getLogger(__name__)

router = APIRouter(prefix="/practice", tags=["practice"])
client_router = APIRouter(prefix="/accounts/me/coaches", tags=["practice"])


def _display_name(a: Account | None) -> str:
    if a is None:
        return ""
    full = " ".join(p for p in (a.first_name, a.last_name) if p).strip()
    return full or (a.name or "").strip()


def _http(e: practice.PracticeError) -> HTTPException:
    status_code = 404 if e.code == "not_found" else 409
    return HTTPException(status_code=status_code, detail={"code": e.code, "message": e.message})


# ── coach side ───────────────────────────────────────────────────────────────


class ClientLinkOut(BaseModel):
    id: UUID
    client_email: str
    client_name: str | None
    status: str
    share_profile: bool
    share_strategy: bool
    share_search: bool
    invited_at: datetime
    responded_at: datetime | None
    last_viewed_at: datetime | None

    @classmethod
    def build(cls, link: PractitionerLink, client: Account | None) -> ClientLinkOut:
        # The client's name and current email are shown only once they have
        # accepted. Before that — and after a decline or revocation — the
        # coach sees just the address they typed themselves.
        linked = link.status == "active" and client is not None
        return cls(
            id=link.id,
            client_email=client.email if linked else link.client_email,
            client_name=(_display_name(client) or None) if linked else None,
            status=link.status,
            share_profile=link.share_profile,
            share_strategy=link.share_strategy,
            share_search=link.share_search,
            invited_at=link.invited_at,
            responded_at=link.responded_at,
            last_viewed_at=link.last_viewed_at,
        )


class InviteIn(BaseModel):
    email: EmailStr
    note: str | None = Field(default=None, max_length=practice.MAX_NOTE_CHARS)


@router.get("/clients", response_model=list[ClientLinkOut])
def list_clients(
    me: Account = Depends(require_practitioner),
    db: Session = Depends(get_db),
) -> list[ClientLinkOut]:
    return [ClientLinkOut.build(link, client) for link, client in practice.roster(db, me.id)]


@router.post("/invites", response_model=ClientLinkOut, status_code=201)
def invite_client(
    body: InviteIn,
    request: Request,
    me: Account = Depends(require_practitioner),
    db: Session = Depends(get_db),
) -> ClientLinkOut:
    # An invitation sends email to an address the coach chose. Capped per
    # coach per day so a coach account cannot be used as a mail cannon, and
    # per recipient so one address cannot be re-mailed repeatedly.
    rate_limit.check_keyed(
        "practice_invite", str(me.id), max_calls=30, window_seconds=86400,
        detail="You've sent a lot of invitations today — please try again tomorrow.",
    )
    email = practice.normalise_email(str(body.email))
    rate_limit.check_keyed(
        "practice_invite_to", f"{me.id}:{email}", max_calls=3, window_seconds=86400,
        detail="This person has already been invited recently.",
    )
    try:
        link, send_email = practice.invite(db, me, email, body.note)
    except practice.PracticeError as e:
        raise _http(e) from e
    _emit_auth_event(
        db, account_id=me.id, event_type="practice_invite_sent", request=request,
        meta={"link_id": str(link.id)},
    )
    db.commit()
    db.refresh(link)

    # Best-effort and after the commit, like the other notices: the invitation
    # exists (the client sees it on sign-in) even if the mail provider is down.
    if send_email:
        try:
            mailer.send_practice_invite(
                to=link.client_email,
                coach_name=_display_name(me) or me.email,
                note=link.note,
                base_url=settings.base_url,
                language=me.interface_language or "en",
            )
        except Exception:
            log.exception("practice: invitation email not sent for link=%s", link.id)
    return ClientLinkOut.build(link, None)


@router.delete("/clients/{link_id}", status_code=204)
def remove_client(
    link_id: UUID,
    request: Request,
    me: Account = Depends(require_practitioner),
    db: Session = Depends(get_db),
) -> Response:
    try:
        link = practice.remove_by_practitioner(db, me.id, link_id)
    except practice.PracticeError as e:
        raise _http(e) from e
    # Recorded against the client too, when there is one: it is their data
    # the access was to.
    _emit_auth_event(
        db, account_id=link.client_account_id or me.id,
        event_type="practice_link_ended", request=request,
        meta={"link_id": str(link.id), "by": "practitioner"},
    )
    db.commit()
    return Response(status_code=204)


# ── client side ──────────────────────────────────────────────────────────────


class CoachLinkOut(BaseModel):
    id: UUID
    coach_name: str
    coach_email: str
    status: str
    note: str | None
    share_profile: bool
    share_strategy: bool
    share_search: bool
    invited_at: datetime
    responded_at: datetime | None

    @classmethod
    def build(cls, link: PractitionerLink, coach: Account) -> CoachLinkOut:
        return cls(
            id=link.id,
            coach_name=_display_name(coach) or coach.email,
            coach_email=coach.email,
            status=link.status,
            note=link.note,
            share_profile=link.share_profile,
            share_strategy=link.share_strategy,
            share_search=link.share_search,
            invited_at=link.invited_at,
            responded_at=link.responded_at,
        )


class ScopesIn(BaseModel):
    """What the client agrees to share. All default to off: sharing is opt-in
    per scope, and accepting with everything off is a valid choice."""

    share_profile: bool = False
    share_strategy: bool = False
    share_search: bool = False


class ScopesPatch(BaseModel):
    share_profile: bool | None = None
    share_strategy: bool | None = None
    share_search: bool | None = None


def _scope_meta(link: PractitionerLink) -> dict:
    return {
        "link_id": str(link.id),
        "practitioner": str(link.practitioner_account_id),
        "profile": link.share_profile,
        "strategy": link.share_strategy,
        "search": link.share_search,
    }


def _coach_of(db: Session, link: PractitionerLink) -> Account:
    coach = db.get(Account, link.practitioner_account_id)
    if coach is None:  # FK is CASCADE, so this cannot outlive the coach
        raise HTTPException(status_code=404, detail="Not found")
    return coach


@client_router.get("", response_model=list[CoachLinkOut])
def my_coaches(
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> list[CoachLinkOut]:
    return [CoachLinkOut.build(link, coach) for link, coach in practice.links_for_client(db, me)]


@client_router.post("/{link_id}/accept", response_model=CoachLinkOut)
def accept_invitation(
    link_id: UUID,
    body: ScopesIn,
    request: Request,
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> CoachLinkOut:
    try:
        link = practice.accept(
            db, me, link_id,
            share_profile=body.share_profile,
            share_strategy=body.share_strategy,
            share_search=body.share_search,
        )
    except practice.PracticeError as e:
        raise _http(e) from e
    # The consent record: who was granted what, when, from where. Append-only
    # and kept when the link is later revoked.
    _emit_auth_event(
        db, account_id=me.id, event_type="practice_sharing_granted", request=request,
        meta=_scope_meta(link),
    )
    db.commit()
    db.refresh(link)
    return CoachLinkOut.build(link, _coach_of(db, link))


@client_router.post("/{link_id}/decline", status_code=204)
def decline_invitation(
    link_id: UUID,
    request: Request,
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> Response:
    try:
        link = practice.decline(db, me, link_id)
    except practice.PracticeError as e:
        raise _http(e) from e
    _emit_auth_event(
        db, account_id=me.id, event_type="practice_invite_declined", request=request,
        meta={"link_id": str(link.id)},
    )
    db.commit()
    return Response(status_code=204)


@client_router.patch("/{link_id}", response_model=CoachLinkOut)
def update_sharing(
    link_id: UUID,
    body: ScopesPatch,
    request: Request,
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> CoachLinkOut:
    try:
        link = practice.set_scopes(
            db, me, link_id,
            share_profile=body.share_profile,
            share_strategy=body.share_strategy,
            share_search=body.share_search,
        )
    except practice.PracticeError as e:
        raise _http(e) from e
    _emit_auth_event(
        db, account_id=me.id, event_type="practice_sharing_changed", request=request,
        meta=_scope_meta(link),
    )
    db.commit()
    db.refresh(link)
    return CoachLinkOut.build(link, _coach_of(db, link))


@client_router.delete("/{link_id}", status_code=204)
def stop_sharing(
    link_id: UUID,
    request: Request,
    me: Account = Depends(current_account),
    db: Session = Depends(get_db),
) -> Response:
    try:
        link = practice.revoke_by_client(db, me, link_id)
    except practice.PracticeError as e:
        raise _http(e) from e
    _emit_auth_event(
        db, account_id=me.id, event_type="practice_link_ended", request=request,
        meta={"link_id": str(link.id), "by": "client"},
    )
    db.commit()
    return Response(status_code=204)
