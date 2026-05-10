"""Signed-cookie session: account cookie (30d) + active profile cookie (8h)."""

from itsdangerous import BadSignature, URLSafeSerializer

from app.config import settings

COOKIE_NAME = "ja_session"
PROFILE_COOKIE_NAME = "ja_profile"

_account_ser = URLSafeSerializer(settings.app_secret, salt="account-session")
_profile_ser = URLSafeSerializer(settings.app_secret, salt="profile-session")


def encode_account(account_id: str) -> str:
    return _account_ser.dumps({"account_id": account_id})


def decode_account(token: str) -> str | None:
    try:
        data = _account_ser.loads(token)
    except BadSignature:
        return None
    return data.get("account_id")


def encode_profile(profile_id: str) -> str:
    return _profile_ser.dumps({"profile_id": profile_id})


def decode_profile(token: str) -> str | None:
    try:
        data = _profile_ser.loads(token)
    except BadSignature:
        return None
    return data.get("profile_id")


# Legacy helpers kept for the one-step old session cookie still in use
# until full auth rollout; can be removed after migration to two-cookie arch.
def encode(profile_id: str) -> str:
    return encode_profile(profile_id)


def decode(token: str) -> str | None:
    return decode_profile(token)
