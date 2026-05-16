"""Magic-link email authentication endpoints."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import current_account_id
from app.config import settings
from app.db import get_db
from app.models.account import Account, MagicToken, generate_token, hash_token
from app.services import mailer, rate_limit
from app.services.mailer import SUPPORTED_LANGUAGES
from app.services.seed import seed_account_defaults
from app.services.session import (
    COOKIE_NAME,
    decode_account,
    encode_account,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_TOKEN_TTL_MINUTES = 15
# Signup-vs-login analytics derives from the token TTL: a still-valid
# token implies the account can be at most _TOKEN_TTL_MINUTES old at
# successful verify. A young account + a successful verify == this is
# the first verify for that account == signup. Coupling them in code so
# changing the TTL automatically moves the signup window.
_FRESH_SIGNUP_WINDOW = timedelta(minutes=_TOKEN_TTL_MINUTES)


def _is_secure(request: Request) -> bool:
    """Detect HTTPS from X-Forwarded-Proto (nginx) or request scheme."""
    fwd = request.headers.get("x-forwarded-proto", "").lower()
    if fwd:
        return fwd == "https"
    return request.url.scheme == "https"


class RequestBody(BaseModel):
    email: EmailStr
    # Mother-tongue / app + coach language. Optional; defaults to 'en'.
    interface_language: str | None = Field(default=None, pattern="^(en|it|es|fr)$")
    # Default language for generated CVs / cover letters. Optional; defaults to 'en'.
    cv_language: str | None = Field(default=None, pattern="^(en|it|es|fr)$")


class AccountOut(BaseModel):
    id: UUID
    email: str
    name: str
    interface_language: str
    cv_language: str


@router.post("/request", status_code=200)
def request_magic_link(
    body: RequestBody,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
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

    requested_interface = body.interface_language if body.interface_language in SUPPORTED_LANGUAGES else None
    requested_cv = body.cv_language if body.cv_language in SUPPORTED_LANGUAGES else None

    account = db.query(Account).filter(Account.email == email).first()
    is_new_account = False
    if not account:
        account = Account(
            email=email,
            interface_language=requested_interface or "en",
            cv_language=requested_cv or "en",
        )
        db.add(account)
        db.flush()
        is_new_account = True
    else:
        # Allow re-signup attempts to update language preferences on existing accounts.
        if requested_interface and account.interface_language != requested_interface:
            account.interface_language = requested_interface
        if requested_cv and account.cv_language != requested_cv:
            account.cv_language = requested_cv

    raw = generate_token()
    token = MagicToken(
        account_id=account.id,
        token_hash=hash_token(raw),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=_TOKEN_TTL_MINUTES),
    )
    db.add(token)
    db.commit()

    # Seed the strategy library on first signup so the account has the default
    # CV slots + achievement/positioning docs ready when the user lands on home.
    # Idempotent on two layers: pre-check (existing MasterCV row) + IntegrityError
    # fallback if a concurrent magic-link request races past the pre-check. Runs
    # after commit so a seeding failure doesn't block magic-link delivery.
    if is_new_account:
        try:
            seed_account_defaults(db, account.id)
        except Exception:
            import logging
            logging.getLogger(__name__).exception(
                "Failed to seed defaults for new account %s — login will still proceed",
                account.id,
            )

    try:
        mailer.send_magic_link(email, raw, settings.base_url, language=account.interface_language)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Failed to send magic link to %s", email)

    return {"ok": True}


@router.get("/verify")
def verify_magic_link(
    token: str,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    h = hash_token(token)
    now = datetime.now(timezone.utc)

    row = (
        db.query(MagicToken)
        .filter(
            MagicToken.token_hash == h,
            MagicToken.used_at.is_(None),
            MagicToken.expires_at > now,
        )
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired token")

    row.used_at = now
    db.commit()

    secure = _is_secure(request)
    cookie_val = encode_account(str(row.account_id))
    response.set_cookie(
        key=COOKIE_NAME,
        value=cookie_val,
        httponly=True,
        secure=secure,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )

    # Signup vs login disambiguated via _FRESH_SIGNUP_WINDOW (see module
    # top). The same boolean drives the frontend's post-verify routing:
    # signups → /onboarding, logins → /home (existing accounts may carry
    # an empty intent_path because they predate the onboarding flow).
    from app.services.analytics import track
    account = db.get(Account, row.account_id)
    is_new_account = False
    if account is not None:
        is_new_account = (now - account.created_at) < _FRESH_SIGNUP_WINDOW
        event = "signup_completed" if is_new_account else "login_completed"
        track(event, account_id=row.account_id)

    return {
        "ok": True,
        "account_id": str(row.account_id),
        "is_new_account": is_new_account,
    }


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    secure = _is_secure(request)
    response.delete_cookie(key=COOKIE_NAME, httponly=True, secure=secure, samesite="lax")
    return {"ok": True}


@router.get("/me")
def me(
    session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> AccountOut:
    if not session:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    aid = decode_account(session)
    if not aid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    account = db.get(Account, UUID(aid))
    if not account:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found")
    return AccountOut(
        id=account.id,
        email=account.email,
        name=account.name,
        interface_language=account.interface_language,
        cv_language=account.cv_language,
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
            interface_language=account.interface_language,
            cv_language=account.cv_language,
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
    )
