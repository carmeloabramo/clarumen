"""Signed-cookie session: account cookie (30d).

Bucket B B4 — sessions table cutover. The cookie now carries an opaque
``session_id`` (uuid) that resolves to a row in ``auth_sessions``; the
prior v1 cookie carried ``account_id`` directly. The signer salt bumped
from ``account-session`` to ``account-session-v2`` to force a one-time
forced logout at deploy (every v1 cookie becomes BadSignature). The
forced re-authentication is acceptable in private beta; it is the
mechanism by which the new sessions-table check becomes mandatory.

Bucket A A3 — secret split. Reads ``SESSION_SECRET`` for cookie signing
(required ``Settings`` field since 2026-06-10; the ``APP_SECRET``
fallback is gone, so a deployment without it fails at boot). A leaked
SESSION_SECRET still allows cookie forgery, but no longer decrypts the
data-at-rest key (which lives under ``DATA_ENCRYPTION_KEY`` in
``app/services/crypto.py``). One secret, one job.

The legacy v1 decoders (``encode_account`` / ``decode_account``) were
removed in the Batch 6 cleanup: they never had a live caller after the
cutover (``deps`` resolves v2 only), and the cutover shipped as a
forced rotation — v1 cookies in the wild were signed with the retired
``APP_SECRET``, so no real cookie could ever validate against the v1
salt under ``SESSION_SECRET`` anyway. The salt-bump invariant is still
pinned by ``tests/test_auth_sessions.py`` with an inline v1-salted
serializer.
"""

import logging

from itsdangerous import BadSignature, URLSafeSerializer

from app.config import settings

log = logging.getLogger(__name__)

COOKIE_NAME = "ja_session"


def _session_secret() -> str:
    """Return the cookie-signing secret (required Settings field)."""
    return settings.session_secret


# v2 — payload is {"session_id": <uuid str>}; cookie resolves to an
# auth_sessions row instead of an account_id directly.
_session_ser = URLSafeSerializer(_session_secret(), salt="account-session-v2")


def encode_session(session_id: str) -> str:
    """Sign + serialise a session_id into the cookie value (v2 salt)."""
    return _session_ser.dumps({"session_id": session_id})


def decode_session(token: str) -> str | None:
    """Verify + extract session_id from a v2 cookie. Returns None on
    BadSignature (v1 cookie / forged cookie / salt-rotated cookie).
    """
    try:
        data = _session_ser.loads(token)
    except BadSignature:
        return None
    return data.get("session_id")
