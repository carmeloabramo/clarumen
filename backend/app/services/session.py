"""Signed-cookie session: account cookie (30d)."""

from itsdangerous import BadSignature, URLSafeSerializer

from app.config import settings

COOKIE_NAME = "ja_session"

_account_ser = URLSafeSerializer(settings.app_secret, salt="account-session")


def encode_account(account_id: str) -> str:
    return _account_ser.dumps({"account_id": account_id})


def decode_account(token: str) -> str | None:
    try:
        data = _account_ser.loads(token)
    except BadSignature:
        return None
    return data.get("account_id")
