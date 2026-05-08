"""Signed-cookie session: stores active profile_id."""

from itsdangerous import BadSignature, URLSafeSerializer

from app.config import settings

COOKIE_NAME = "ja_session"
_serializer = URLSafeSerializer(settings.app_secret, salt="session")


def encode(profile_id: str) -> str:
    return _serializer.dumps({"profile_id": profile_id})


def decode(token: str) -> str | None:
    try:
        data = _serializer.loads(token)
    except BadSignature:
        return None
    return data.get("profile_id")
