"""Magic-link email authentication endpoints."""

import hmac
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import _IDLE_TIMEOUT, current_account_id, current_session
from app.config import settings
from app.db import get_db
from app.models.account import (
    Account,
    EmailChangeToken,
    MagicToken,
    generate_token,
    hash_token,
)
from app.models.auth_session import AuthSession
from app.models.invite_code import InviteCode
from app.models.platform import PlatformConfig
from app.services import invites, mailer, practice, rate_limit, signup_cap
from app.services.mailer import SUPPORTED_LANGUAGES
from app.services.seed import seed_account_defaults
from app.services.session import (
    COOKIE_NAME,
    decode_session,
    encode_session,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_TOKEN_TTL_MINUTES = 15
# Step-up window for changing the login email (security-auditor P2). The change
# requires a session that authenticated within this window — a long-lived
# (possibly hijacked) cookie alone is not enough. The frontend maps the 403 to
# a "sign in again" prompt.
_EMAIL_CHANGE_REAUTH_WINDOW = timedelta(hours=1)


def _is_secure(request: Request) -> bool:
    """Detect HTTPS from X-Forwarded-Proto (nginx) or request scheme."""
    fwd = request.headers.get("x-forwarded-proto", "").lower()
    if fwd:
        return fwd == "https"
    return request.url.scheme == "https"


def _emit_auth_event(
    db: Session,
    *,
    account_id: UUID | None,
    event_type: str,
    request: Request,
    meta: dict | None = None,
) -> None:
    """Bucket A A5 — append-only audit row for any authentication event.

    Event types in current use: magic_link_requested, magic_link_invalidated,
    verify_success, verify_failure, logout. Future: key_decrypt (when crypto
    actually has callers), admin_action. GDPR Art. 33 forensics primitive —
    "what did the attacker access" becomes answerable from this table.
    """
    from app.models.auth_event import AuthEvent
    from app.services import rate_limit as _rl

    ua = request.headers.get("user-agent", "")[:512] or None
    ip = _rl.client_ip(request)
    db.add(
        AuthEvent(
            account_id=account_id,
            event_type=event_type,
            ip=ip,
            ua=ua,
            request_id=getattr(request.state, "request_id", None),
            meta=meta,
        )
    )


def _is_new_device(
    db: Session, account_id: UUID, current_session_id: UUID, ua: str | None
) -> bool:
    """True when no prior session for this account used this user-agent.

    UA is the stable-ish device fingerprint; IP churns too much (mobile
    networks) to notify on without crying wolf. Returns False when the UA is
    unknown — we can't fingerprint, so we don't notify. Revoked sessions still
    count as "seen": the point is whether the owner has ever used this device.
    """
    if not ua:
        return False
    from sqlalchemy import exists, select

    seen = db.execute(
        select(
            exists().where(
                AuthSession.account_id == account_id,
                AuthSession.id != current_session_id,
                AuthSession.ua == ua,
            )
        )
    ).scalar()
    return not seen


class RequestBody(BaseModel):
    email: EmailStr
    # Mother-tongue / app + coach language. Optional; defaults to 'en'.
    interface_language: str | None = Field(default=None, pattern="^(en|it|es|fr)$")
    # Default language for generated CVs / cover letters. Optional; defaults to 'en'.
    cv_language: str | None = Field(default=None, pattern="^(en|it|es|fr)$")
    # Friends-and-family signup gate. Only consulted when platform
    # invites_required is on AND the email is new. Length-capped defensively.
    invite_code: str | None = Field(default=None, max_length=128)


class AccountOut(BaseModel):
    id: UUID
    email: str
    name: str
    interface_language: str
    cv_language: str
    # GDPR Art. 9(2)(a) coach consent (migration 0200). Carried on the
    # lightweight /auth/me payload — not only /accounts/me — because the
    # route-level CoachConsentGate reads it on every coach page load and
    # `hooks/useAccount.ts` caches this response at module scope. Putting it
    # only on the heavier endpoint would mean a second fetch per coach render.
    #
    # EVERY construction of this model must pass it explicitly. The default
    # exists for schema compatibility, and defaulting to False is the safe
    # direction (gate closed), but a PATCH /auth/me that omitted it would
    # write `coach_consent: false` into the module-scoped cache and lock a
    # consented user out of their own coach until reload.
    coach_consent: bool = False


# Login binding (A4): a random value set as an HttpOnly cookie on the browser
# that asks for a link; its sha256 rides on the magic token. /auth/verify signs
# in silently only when the same browser opens the link, and asks "continue as
# a***@x.com?" otherwise — so a link to someone else's account can't sign you in
# without you seeing whose account it is (login CSRF).
LOGIN_BINDING_COOKIE = "clarumen_login_binding"


def _set_login_binding(request: Request, response: Response) -> str:
    raw = generate_token()
    response.set_cookie(
        key=LOGIN_BINDING_COOKIE,
        value=raw,
        httponly=True,
        secure=_is_secure(request),
        samesite="lax",
        max_age=_TOKEN_TTL_MINUTES * 60,
        domain=settings.cookie_domain,
    )
    return hash_token(raw)


def _mask_email(email: str) -> str:
    """'alice@example.com' -> 'a***@example.com'. Shown only to someone who
    already holds a valid sign-in link for that account."""
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"


def _require_magic_links() -> None:
    """Self-hosted installs that sign in by password or Google only
    (MAGIC_LINK_ENABLED=false) refuse magic-link requests outright; no account
    is created here either. Same answer for every address."""
    if not settings.magic_link_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


@router.post("/request", status_code=200)
def request_magic_link(
    body: RequestBody,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    """Send a sign-in link. Answers {"ok": true} for every address — known,
    new, or refused for want of an invite — so the response can't be used to
    learn who has an account. A refused sign-up is explained by email instead."""
    _require_magic_links()
    email = body.email.lower().strip()
    # Pre-launch security audit P0 #8: rate-limit /auth/request on both
    # email AND originating IP. Closes (a) mailbox-bomb (sending unlimited
    # magic-link emails to one user) and (b) account-enumeration via
    # response-timing on the new-account branch. IP check fires FIRST —
    # the common bot-many-emails-one-IP attack hits the IP cap (10/hr)
    # before it has burned through three distinct email buckets, so the
    # cheaper check short-circuits the more expensive one. Limits are
    # intentionally generous so legitimate "I lost the email, resend"
    # loops still work within a session.
    rate_limit.check_keyed(
        "auth_ip", rate_limit.client_ip(request), max_calls=10, window_seconds=3600,
        detail="Too many magic-link requests from your network — please try again in an hour.",
    )
    rate_limit.check_keyed(
        "auth_email", email, max_calls=3, window_seconds=3600,
        detail="Too many magic-link requests for this email — please try again in an hour.",
    )

    requested_interface = (
        body.interface_language if body.interface_language in SUPPORTED_LANGUAGES else None
    )
    requested_cv = body.cv_language if body.cv_language in SUPPORTED_LANGUAGES else None

    account = db.query(Account).filter(Account.email == email).first()
    is_new_account = False
    pending_invite_id: UUID | None = None

    # Friends-and-family gate (migration 0174). Applies to a new address and
    # to an account that has never signed in and was never admitted by a code
    # (A4 creates the account at request but redeems the code at verify, so
    # "the row exists" no longer means "the gate was passed"). Accounts that
    # have signed in before skip it. A coach's open invitation for this exact
    # address counts as an invite: the link still goes to that mailbox, so it
    # admits the owner of the address and nobody else.
    # Invite-only beta signup cap (migration 0209). Checked before the invite
    # gate so a full beta doesn't hold anyone's code hostage, and for every
    # address that hasn't signed in yet, invited or not. Refused by email, same
    # as a missing invite, so the response still says nothing about the address.
    # /auth/verify enforces the cap again under a lock; this is the early no.
    if (account is None or account.first_verified_at is None) and signup_cap.is_full(db):
        _emit_auth_event(
            db,
            account_id=account.id if account is not None else None,
            event_type="signup_refused",
            request=request,
            meta={"reason": "signup_cap_reached"},
        )
        db.commit()
        lang = requested_interface or (account.interface_language if account else "en")
        try:
            mailer.send_signups_closed(email, language=lang)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Failed to send signups-closed notice")
        return {"ok": True}

    cfg = db.get(PlatformConfig, 1)
    unadmitted = account is None or (
        account.first_verified_at is None and account.invite_code_id is None
    )
    if (
        cfg is not None
        and cfg.invites_required
        and unadmitted
        and not practice.has_pending_invite(db, email)
    ):
        code = invites.peek(db, body.invite_code)
        if code is None:
            _emit_auth_event(
                db,
                account_id=account.id if account is not None else None,
                event_type="signup_refused",
                request=request,
                meta={
                    "reason": "invite_invalid"
                    if (body.invite_code or "").strip()
                    else "invite_required"
                },
            )
            db.commit()
            lang = requested_interface or (account.interface_language if account else "en")
            try:
                mailer.send_invite_required(email, settings.base_url, language=lang)
            except Exception:
                import logging
                logging.getLogger(__name__).exception("Failed to send invite-required notice")
            return {"ok": True}
        # Redeemed at /auth/verify, once the requester has proved the mailbox
        # is theirs — so links requested for made-up addresses can't use it up.
        pending_invite_id = code.id

    if account is None:
        # B14: the signup form no longer shows a CV-language picker. If the
        # client sends only interface_language (auto-detected from the
        # browser) we default cv_language to match it — semantically "I see
        # the UI in X, my CVs should default to X too." Falls through to
        # "en" when neither is supplied.
        new_interface = requested_interface or "en"
        new_cv = requested_cv or requested_interface or "en"
        account = Account(
            email=email,
            interface_language=new_interface,
            cv_language=new_cv,
        )
        db.add(account)
        db.flush()
        is_new_account = True
    # An existing account's language preferences are NOT taken from this
    # unauthenticated request (A4): anyone can post any address here, and
    # changing a stranger's settings needs a session. Settings is where a
    # signed-in user changes them.

    # Bucket A A17 — invalidate any unused tokens for this account before
    # issuing a new one. Without this, every resend stacks valid tokens for
    # 15 minutes and widens the bypass window for any logged/intercepted
    # token. The new row below is the only valid token after this UPDATE.
    db.execute(
        update(MagicToken)
        .where(MagicToken.account_id == account.id, MagicToken.used_at.is_(None))
        .values(used_at=datetime.now(UTC))
    )

    raw = generate_token()
    token = MagicToken(
        account_id=account.id,
        token_hash=hash_token(raw),
        expires_at=datetime.now(UTC) + timedelta(minutes=_TOKEN_TTL_MINUTES),
        browser_binding_hash=_set_login_binding(request, response),
        invite_code_id=pending_invite_id,
    )
    db.add(token)

    # Bucket A A5 — auth_events audit row for the magic-link request.
    # Append-only; never updated. Survives token deletion via FK SET NULL.
    _emit_auth_event(
        db,
        account_id=account.id,
        event_type="magic_link_requested",
        request=request,
        meta={"is_new_account": is_new_account},
    )

    db.commit()

    # Strategy-library seeding moved to /auth/verify (P1-5): the multi-row
    # seed ran only on the new-email branch here, giving this UNauthenticated
    # endpoint a measurable latency split — a registration oracle. Verify is
    # gated on mailbox proof, so its timing reveals nothing to an attacker.
    # Nothing between request and verify can observe the unseeded account:
    # every reader of the seeded rows sits behind an authenticated session.

    try:
        mailer.send_magic_link(email, raw, settings.base_url, language=account.interface_language)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Failed to send magic link to %s", email)

    return {"ok": True}


class VerifyBody(BaseModel):
    token: str = Field(min_length=1, max_length=512)
    # Set by the "Continue as a***@x.com?" button: the user has seen whose
    # account the link opens and wants it, although this browser didn't ask
    # for the link.
    confirm: bool = False


# Bucket A A2 — verify is POST-only. Magic-link URL goes to the FRONTEND
# /verify route (a static SPA load that doesn't burn the token). The SPA
# then POSTs the token to this endpoint. Corporate email scanners (Outlook
# Safe Links, Mimecast, Proofpoint) that do GET-only link previews can no
# longer consume the token before the human clicks. A GET request to this
# endpoint returns 405 Method Not Allowed, which is the desired behaviour.
@router.post("/verify")
def verify_magic_link(
    body: VerifyBody,
    request: Request,
    response: Response,
    binding: str | None = Cookie(default=None, alias=LOGIN_BINDING_COOKIE),
    session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> dict:
    h = hash_token(body.token)
    now = datetime.now(UTC)

    row = (
        db.query(MagicToken)
        .filter(
            MagicToken.token_hash == h,
            MagicToken.used_at.is_(None),
            MagicToken.expires_at > now,
        )
        # Lock the row: two concurrent verifies of one link must not both
        # pass the used_at check (two sessions, invite claimed twice).
        .with_for_update()
        .first()
    )
    if not row:
        _emit_auth_event(
            db,
            account_id=None,
            event_type="verify_failure",
            request=request,
            meta={"reason": "invalid_or_expired_token"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired token"
        )

    # Login binding (A4). Same browser that asked → sign in. Any other
    # browser (another device, or a link someone else requested) → tell the
    # page whose account this is and wait for an explicit "continue". The
    # token is NOT spent on this answer, so the confirm can reuse it.
    same_browser = (
        binding is not None
        and row.browser_binding_hash is not None
        and hmac.compare_digest(hash_token(binding), row.browser_binding_hash)
    )
    if not same_browser and not body.confirm:
        target = db.get(Account, row.account_id)
        _emit_auth_event(
            db,
            account_id=row.account_id,
            event_type="verify_confirmation_required",
            request=request,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "confirm_sign_in",
                "email_hint": _mask_email(target.email) if target else "",
            },
        )

    row.used_at = now

    # Signup cap (migration 0209), the binding check: a first sign-in takes a
    # seat under an advisory lock held until this transaction commits, so a
    # burst of new users can't overshoot the cap. Runs before invite
    # redemption so a refused sign-in doesn't spend the code.
    first_target = db.get(Account, row.account_id)
    if (
        first_target is not None
        and first_target.first_verified_at is None
        and not signup_cap.reserve_seat(db)
    ):
        _emit_auth_event(
            db,
            account_id=row.account_id,
            event_type="verify_failure",
            request=request,
            meta={"reason": "signup_cap_reached"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "signups_closed",
                "message": "The beta is full right now, so no new accounts can be "
                "created. You're welcome to try again later.",
            },
        )

    # Invite redemption (A4): the code given at /auth/request is claimed now,
    # after mailbox proof. Only for an account that hasn't signed in before
    # and wasn't admitted already. If the code was used up in between, the
    # sign-in fails and the user is told why.
    if row.invite_code_id is not None:
        target = db.get(Account, row.account_id)
        if (
            target is not None
            and target.first_verified_at is None
            and target.invite_code_id is None
        ):
            if not invites.claim_by_id(db, row.invite_code_id):
                _emit_auth_event(
                    db,
                    account_id=row.account_id,
                    event_type="verify_failure",
                    request=request,
                    meta={"reason": "invite_no_longer_valid"},
                )
                db.commit()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail={
                        "code": "invite_invalid",
                        "message": "Your invite code has been used up or has expired "
                        "since you asked for this link.",
                    },
                )
            target.invite_code_id = row.invite_code_id
            # Beta-tester codes (migration 0209): full features, never billed.
            # Daily LLM spend limits still apply to the account.
            code = db.get(InviteCode, row.invite_code_id)
            if code is not None and code.grants_full_access:
                target.billing_exempt = True

    # A cookie this browser already carried (another account, or an older
    # session of this one) is replaced below — revoke its row too, so the
    # replaced session doesn't stay valid server-side with nobody holding it.
    if session:
        old_sid = decode_session(session)
        try:
            old = db.get(AuthSession, UUID(old_sid)) if old_sid else None
        except ValueError:
            old = None
        if old is not None and old.revoked_at is None:
            old.revoked_at = now
            _emit_auth_event(
                db,
                account_id=old.account_id,
                event_type="session_replaced",
                request=request,
                meta={"session_id": str(old.id)},
            )

    # Bucket B B4 — create a server-side session row. Cookie now carries
    # session_id (v2 salt), not account_id. The auth_sessions row drives
    # revocation, idle timeout, and the "logout everywhere" lever.
    ua = (request.headers.get("user-agent") or "")[:512] or None
    ip = rate_limit.client_ip(request)
    auth_session = AuthSession(
        account_id=row.account_id,
        ua=ua,
        ip=ip,
    )
    db.add(auth_session)
    db.flush()

    secure = _is_secure(request)
    cookie_val = encode_session(str(auth_session.id))
    response.set_cookie(
        key=COOKIE_NAME,
        value=cookie_val,
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
        # None = host-only (local dev / NAS); ".clarumen.com" at the
        # Cloudflare Pages + Render subdomain split. Every delete_cookie for
        # this cookie must pass the same domain or the delete no-ops.
        domain=settings.cookie_domain,
    )
    response.delete_cookie(
        key=LOGIN_BINDING_COOKIE,
        httponly=True,
        secure=secure,
        samesite="lax",
        domain=settings.cookie_domain,
    )

    # Signup vs login keys on first-verify, tracked by the set-once
    # accounts.first_verified_at column (migration 0189): NULL == this is the
    # account's first successful verify == signup, and we stamp it now. Durable,
    # unlike the old account-age heuristic (a re-login within the 15-min token
    # TTL misread as a signup) or an auth_sessions row count (the 90-day
    # retention sweep deletes revoked rows). The same boolean drives the
    # frontend's post-verify routing: signups → /onboarding, logins → /home.
    from app.services.analytics import track
    account = db.get(Account, row.account_id)
    is_new_account = False
    is_new_device = False
    if account is not None:
        is_new_account = account.first_verified_at is None
        if is_new_account:
            account.first_verified_at = now
        event = "signup_completed" if is_new_account else "login_completed"
        track(event, account_id=row.account_id)
        # Computed inside the transaction (the just-created session is excluded
        # by id). Used after commit to send the new-device notice.
        is_new_device = _is_new_device(db, row.account_id, auth_session.id, ua)

    _emit_auth_event(
        db,
        account_id=row.account_id,
        event_type="verify_success",
        request=request,
        meta={"is_new_account": is_new_account, "session_id": str(auth_session.id)},
    )
    _emit_auth_event(
        db,
        account_id=row.account_id,
        event_type="session_created",
        request=request,
        meta={"session_id": str(auth_session.id)},
    )

    db.commit()

    # Seed the strategy library on first verified signup so the account has
    # the default CV slots + achievement/positioning docs ready on home.
    # Moved here from /auth/request (P1-5 timing oracle — see that handler).
    # Deliberately NOT gated on is_new_account: the seeder must run on the
    # first verify no matter how long after signup it lands (a re-requested
    # link days later still needs the defaults). The seeder's own pre-check
    # (any MasterCV row → no-op) makes the every-login call one indexed
    # SELECT; the IntegrityError fallback covers concurrent verifies. Runs
    # after commit so a seeding failure doesn't block login.
    try:
        seed_account_defaults(db, row.account_id)
    except Exception:
        import logging
        logging.getLogger(__name__).exception(
            "Failed to seed defaults for account %s — login will still proceed",
            row.account_id,
        )

    # New-device sign-in notice (security-auditor): a login from a device this
    # account hasn't used before is worth telling the owner about, so a
    # magic-link interception or shared-device takeover is catchable. Suppressed
    # on first signup (every device is "new" then). Runs after commit so a mail
    # failure never blocks login.
    if account is not None and not is_new_account and is_new_device:
        import logging

        log = logging.getLogger(__name__)
        when = now.strftime("%Y-%m-%d %H:%M UTC")
        # Fully isolated best-effort: the session + cookie are already committed
        # above, so a notification failure — the mail send, the audit-row write,
        # OR the commit — must never turn a successful login into a 500. The
        # outer guard swallows anything the inner paths can raise.
        try:
            try:
                mailer.send_new_device_login(
                    account.email,
                    device=ua,
                    when=when,
                    language=account.interface_language,
                )
                event_type = "new_device_login_notified"
            except Exception:
                log.exception(
                    "Failed to send new-device login notice to account %s",
                    row.account_id,
                )
                event_type = "new_device_login_notify_failed"
            _emit_auth_event(
                db,
                account_id=row.account_id,
                event_type=event_type,
                request=request,
                meta={"session_id": str(auth_session.id)},
            )
            db.commit()
        except Exception:
            log.exception("new-device notice bookkeeping failed for %s", row.account_id)
            db.rollback()

    return {
        "ok": True,
        "account_id": str(row.account_id),
        "is_new_account": is_new_account,
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> dict:
    """Revoke the current auth_session row + clear the cookie.

    Idempotent: a logout on an already-revoked / unknown / expired
    session still clears the cookie and returns 200. Avoids the user-
    facing "logout failed" footgun and matches the user's mental model
    that logout always works.
    """
    secure = _is_secure(request)
    aid: UUID | None = None
    sid: UUID | None = None
    if session:
        decoded = decode_session(session)
        if decoded:
            try:
                sid = UUID(decoded)
            except ValueError:
                sid = None
        if sid is not None:
            row = db.get(AuthSession, sid)
            if row is not None and row.revoked_at is None:
                row.revoked_at = datetime.now(UTC)
                aid = row.account_id
    _emit_auth_event(
        db,
        account_id=aid,
        event_type="logout",
        request=request,
        meta={"session_id": str(sid)} if sid else None,
    )
    db.commit()
    response.delete_cookie(
        key=COOKIE_NAME,
        httponly=True,
        secure=secure,
        samesite="lax",
        domain=settings.cookie_domain,
    )
    return {"ok": True}


# ── Active-session management (Bucket B B4) ─────────────────────────────


class AuthSessionOut(BaseModel):
    id: UUID
    created_at: datetime
    last_seen_at: datetime
    ua: str | None
    ip: str | None
    is_current: bool


@router.get("/sessions", response_model=list[AuthSessionOut])
def list_sessions(
    request: Request,
    current: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> list[AuthSessionOut]:
    """List the current account's non-revoked, non-idle-expired sessions,
    newest first.

    Proactive sweep: a session idle past ``_IDLE_TIMEOUT`` only gets its
    ``revoked_at`` set lazily, when someone actually tries to reuse its
    cookie (`deps.py::_resolve_session`). A genuinely abandoned session
    (old device, closed tab — nobody ever retries it) would otherwise sit
    forever with ``revoked_at IS NULL``, showing up here as "active" with
    a `last_seen_at` far past the documented 14-day idle cutoff. Sweep
    the current account's own stale rows on every listing so the page
    people actually check this on is where staleness gets cleaned up.
    """
    from sqlalchemy import select
    from sqlalchemy import update as sa_update

    now = datetime.now(UTC)
    idle_cutoff = now - _IDLE_TIMEOUT
    swept = db.execute(
        sa_update(AuthSession)
        .where(
            AuthSession.account_id == current.account_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.last_seen_at < idle_cutoff,
        )
        .values(revoked_at=now)
    )
    if swept.rowcount:
        _emit_auth_event(
            db,
            account_id=current.account_id,
            event_type="session_idle_expired",
            request=request,
            meta={"count": swept.rowcount},
        )
    db.commit()

    rows = db.execute(
        select(AuthSession)
        .where(
            AuthSession.account_id == current.account_id,
            AuthSession.revoked_at.is_(None),
        )
        .order_by(AuthSession.created_at.desc())
    ).scalars().all()
    return [
        AuthSessionOut(
            id=r.id,
            created_at=r.created_at,
            last_seen_at=r.last_seen_at,
            ua=r.ua,
            ip=str(r.ip) if r.ip is not None else None,
            is_current=(r.id == current.id),
        )
        for r in rows
    ]


@router.delete("/sessions/{session_id}", status_code=204)
def revoke_session(
    session_id: UUID,
    request: Request,
    current: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> Response:
    """Revoke a single session by id. Must belong to the current account.

    Revoking the CURRENT session does NOT clear the user's cookie
    (frontend handles that via subsequent navigation hitting the 401);
    we still mark revoked_at so the next request from this session is
    rejected.
    """
    row = db.get(AuthSession, session_id)
    if row is None or row.account_id != current.account_id:
        raise HTTPException(status_code=404, detail="Session not found")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        _emit_auth_event(
            db,
            account_id=current.account_id,
            event_type="session_revoked",
            request=request,
            meta={"session_id": str(session_id), "by_session_id": str(current.id)},
        )
        db.commit()
    return Response(status_code=204)


@router.post("/sessions/revoke-all", status_code=200)
def revoke_all_other_sessions(
    request: Request,
    current: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> dict:
    """Revoke every session for the current account EXCEPT this one.

    Use case: the user suspects a leaked cookie and wants a clean slate
    without losing their current session. The current session ID is
    excluded by id, not by cookie comparison.
    """
    from sqlalchemy import update as sa_update

    now = datetime.now(UTC)
    result = db.execute(
        sa_update(AuthSession)
        .where(
            AuthSession.account_id == current.account_id,
            AuthSession.id != current.id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    revoked_count = result.rowcount or 0
    if revoked_count > 0:
        _emit_auth_event(
            db,
            account_id=current.account_id,
            event_type="session_revoked_all",
            request=request,
            meta={"revoked_count": revoked_count, "kept_session_id": str(current.id)},
        )
    db.commit()
    return {"ok": True, "revoked": revoked_count}


class EmailChangeRequestBody(BaseModel):
    new_email: EmailStr


@router.post("/email-change/request", status_code=200)
def request_email_change(
    body: EmailChangeRequestBody,
    request: Request,
    current: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
) -> dict:
    """Start a login-email change. Requires a recently authenticated session
    (step-up). Emails a verify link to the NEW address (ownership proof) and a
    heads-up to the OLD address. Returns 409 if the target email already belongs
    to an account.
    """
    aid = current.account_id
    # Step-up reauth: an identity change needs a session that signed in within
    # the re-auth window, so a stale/hijacked cookie alone can't trigger it.
    if datetime.now(UTC) - current.created_at > _EMAIL_CHANGE_REAUTH_WINDOW:
        raise HTTPException(status_code=403, detail="reauth_required")
    new_email = body.new_email.lower().strip()
    account = db.get(Account, aid)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    # Demo mode: a sample account must never acquire a real address (it would
    # then receive mail and could be signed into by magic link).
    if getattr(account, "is_demo", False) is True:
        raise HTTPException(
            status_code=403,
            detail={"code": "demo_account", "message": "Not available in demo mode."},
        )
    if new_email == (account.email or "").lower():
        raise HTTPException(status_code=400, detail="That is already your email")

    rate_limit.check_keyed(
        "email_change_ip", rate_limit.client_ip(request), max_calls=10, window_seconds=3600,
        detail="Too many email-change requests from your network — try again in an hour.",
    )
    rate_limit.check_keyed(
        "email_change_acct", str(aid), max_calls=5, window_seconds=3600,
        detail="Too many email-change requests — try again in an hour.",
    )

    # Enumeration trade-off (flagged for security review): a logged-in user
    # changing their own email gets a clear 409 if the target is taken. The
    # risk is bounded by auth + the rate limits above.
    if db.query(Account).filter(Account.email == new_email).first():
        raise HTTPException(status_code=409, detail="That email is already in use")

    # Invalidate any prior unused change tokens for this account.
    db.execute(
        update(EmailChangeToken)
        .where(EmailChangeToken.account_id == aid, EmailChangeToken.used_at.is_(None))
        .values(used_at=datetime.now(UTC))
    )
    raw = generate_token()
    db.add(
        EmailChangeToken(
            account_id=aid,
            new_email=new_email,
            token_hash=hash_token(raw),
            expires_at=datetime.now(UTC) + timedelta(minutes=_TOKEN_TTL_MINUTES),
        )
    )
    old_email = account.email
    # Store a hash, never the raw address: auth_events is the 90-day forensics
    # log and only SET-NULLs account_id at erasure — a raw email in meta would
    # survive GDPR Art. 17 deletion. A hash keeps correlation without the PII.
    _emit_auth_event(
        db,
        account_id=aid,
        event_type="email_change_requested",
        request=request,
        meta={"new_email_hash": hash_token(new_email)},
    )
    db.commit()

    import logging

    try:
        mailer.send_email_change_verify(
            new_email, raw, settings.base_url, language=account.interface_language
        )
    except Exception:
        logging.getLogger(__name__).exception("Failed to send email-change verify to %s", new_email)
    # The old-address notice is the tripwire for a hijacked-session takeover, so
    # record whether it actually went out — a silent delivery failure must be
    # answerable in forensics.
    try:
        mailer.send_email_change_notice(old_email, new_email, language=account.interface_language)
        _emit_auth_event(
            db, account_id=aid, event_type="email_change_notice_sent", request=request, meta=None
        )
    except Exception:
        logging.getLogger(__name__).exception("Failed to send email-change notice to %s", old_email)
        _emit_auth_event(
            db, account_id=aid, event_type="email_change_notice_failed", request=request, meta=None
        )
    db.commit()

    return {"ok": True}


class EmailChangeConfirmBody(BaseModel):
    token: str = Field(min_length=1, max_length=512)


@router.post("/email-change/confirm", status_code=200)
def confirm_email_change(
    body: EmailChangeConfirmBody,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Confirm a change via the token from the new address. No auth: the token
    is the proof. Swaps the account email and revokes ALL sessions — an identity
    change must force a fresh login on the new address.
    """
    # Unauthenticated endpoint — cap per IP to blunt brute-force / failure-row
    # log-spam (the token itself is 256-bit, so this is defence-in-depth).
    rate_limit.check_keyed(
        "email_change_confirm_ip", rate_limit.client_ip(request),
        max_calls=20, window_seconds=3600,
        detail="Too many attempts — please try again in an hour.",
    )
    h = hash_token(body.token)
    now = datetime.now(UTC)
    row = (
        db.query(EmailChangeToken)
        .filter(
            EmailChangeToken.token_hash == h,
            EmailChangeToken.used_at.is_(None),
            EmailChangeToken.expires_at > now,
        )
        .first()
    )
    if not row:
        _emit_auth_event(
            db, account_id=None, event_type="email_change_failure",
            request=request, meta={"reason": "invalid_or_expired_token"},
        )
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid or expired token")

    account = db.get(Account, row.account_id)
    if not account:
        row.used_at = now
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid or expired token")

    # Re-check the target is still free at confirm time (it could have been
    # claimed between request and confirm). Burn the token either way.
    taken = (
        db.query(Account)
        .filter(Account.email == row.new_email, Account.id != account.id)
        .first()
    )
    if taken:
        row.used_at = now
        _emit_auth_event(
            db, account_id=account.id, event_type="email_change_failure",
            request=request, meta={"reason": "target_taken"},
        )
        db.commit()
        raise HTTPException(status_code=409, detail="That email is now in use")

    old_email = account.email
    account.email = row.new_email
    row.used_at = now
    # Force a clean slate: revoke every session for this account.
    db.execute(
        update(AuthSession)
        .where(AuthSession.account_id == account.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    # ...and spend any sign-in link still outstanding: it went to the old
    # (possibly compromised) mailbox and would otherwise outlive the change.
    db.execute(
        update(MagicToken)
        .where(MagicToken.account_id == account.id, MagicToken.used_at.is_(None))
        .values(used_at=now)
    )
    _emit_auth_event(
        db, account_id=account.id, event_type="email_change_confirmed",
        request=request,
        # Hashes only — see the request handler's note on auth_events + erasure.
        meta={"old_email_hash": hash_token(old_email), "new_email_hash": hash_token(row.new_email)},
    )
    # The soft "still free?" check above is not atomic with this commit; the
    # accounts.email UNIQUE constraint is the real guard. Translate a race
    # (concurrent claim of the same address) into the same 409, not a 500.
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="That email is now in use") from None
    return {"ok": True, "email": account.email}


@router.get("/me")
def me(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AccountOut:
    """Return the current authenticated account. Now goes through the
    canonical ``current_account_id`` dep which enforces session revocation
    + idle timeout via the auth_sessions row; the previous ad-hoc cookie
    decode was bypassing the session layer."""
    account = db.get(Account, aid)
    if not account:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found")
    return AccountOut(
        id=account.id,
        email=account.email,
        name=account.name,
        interface_language=account.interface_language,
        cv_language=account.cv_language,
        coach_consent=account.coach_consent_at is not None,
    )


class AccountLanguageUpdate(BaseModel):
    interface_language: str | None = Field(default=None, pattern="^(en|it|es|fr)$")
    cv_language: str | None = Field(default=None, pattern="^(en|it|es|fr)$")


@router.patch("/me", response_model=AccountOut)
def update_me(
    body: AccountLanguageUpdate,
    account_id: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AccountOut:
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found")
    if body.interface_language is None and body.cv_language is None:
        return AccountOut(
            id=account.id,
            email=account.email,
            # `name` was missing here and is a required field — this no-op
            # branch (both language fields None) would have raised a
            # ValidationError rather than returning. Found 2026-08-28 while
            # adding coach_consent to all three construction sites.
            name=account.name,
            interface_language=account.interface_language,
            cv_language=account.cv_language,
            coach_consent=account.coach_consent_at is not None,
        )
    if body.interface_language is not None:
        account.interface_language = body.interface_language
    if body.cv_language is not None:
        account.cv_language = body.cv_language
    db.commit()
    db.refresh(account)
    return AccountOut(
        id=account.id,
        email=account.email,
        name=account.name,
        interface_language=account.interface_language,
        cv_language=account.cv_language,
        coach_consent=account.coach_consent_at is not None,
    )
