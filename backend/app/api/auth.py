"""Magic-link email authentication endpoints."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.api.deps import current_account_id
from app.config import settings
from app.db import get_db
from app.models.account import MagicToken, Account, generate_token, hash_token
from app.services import mailer
from app.services.mailer import SUPPORTED_LANGUAGES
from app.services.session import (
    COOKIE_NAME,
    PROFILE_COOKIE_NAME,
    decode_account,
    encode_account,
    encode_profile,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_TOKEN_TTL_MINUTES = 15


def _is_secure(request: Request) -> bool:
    """Detect HTTPS from X-Forwarded-Proto (nginx) or request scheme."""
    fwd = request.headers.get("x-forwarded-proto", "").lower()
    if fwd:
        return fwd == "https"
    return request.url.scheme == "https"


class RequestBody(BaseModel):
    email: EmailStr
    preferred_language: str | None = Field(default=None, pattern="^(en|it|es|fr)$")


class AccountOut(BaseModel):
    id: UUID
    email: str
    preferred_language: str


@router.post("/request", status_code=200)
def request_magic_link(body: RequestBody, db: Session = Depends(get_db)) -> dict:
    email = body.email.lower().strip()
    requested_lang = body.preferred_language if body.preferred_language in SUPPORTED_LANGUAGES else None

    account = db.query(Account).filter(Account.email == email).first()
    if not account:
        account = Account(email=email, preferred_language=requested_lang or "en")
        db.add(account)
        db.flush()
    elif requested_lang and account.preferred_language != requested_lang:
        # Allow re-signup attempts to update language preference for existing accounts.
        account.preferred_language = requested_lang

    raw = generate_token()
    token = MagicToken(
        account_id=account.id,
        token_hash=hash_token(raw),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=_TOKEN_TTL_MINUTES),
    )
    db.add(token)
    db.commit()

    try:
        mailer.send_magic_link(email, raw, settings.base_url, language=account.preferred_language)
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
    return {"ok": True, "account_id": str(row.account_id)}


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    secure = _is_secure(request)
    response.delete_cookie(key=COOKIE_NAME, httponly=True, secure=secure, samesite="lax")
    response.delete_cookie(key=PROFILE_COOKIE_NAME, httponly=True, secure=secure, samesite="lax")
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
    return AccountOut(id=account.id, email=account.email, preferred_language=account.preferred_language)


class AccountUpdate(BaseModel):
    preferred_language: str = Field(pattern="^(en|it|es|fr)$")


@router.patch("/me", response_model=AccountOut)
def update_me(
    body: AccountUpdate,
    account_id: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> AccountOut:
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found")
    account.preferred_language = body.preferred_language
    db.commit()
    db.refresh(account)
    return AccountOut(id=account.id, email=account.email, preferred_language=account.preferred_language)
