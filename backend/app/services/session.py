"""Signed-cookie session: account cookie (30d).

Bucket B B4 — sessions table cutover. The cookie now carries an opaque
``session_id`` (uuid) that resolves to a row in ``auth_sessions``; the
prior v1 cookie carried ``account_id`` directly. The signer salt bumped
from ``account-session`` to ``account-session-v2`` to force a one-time
forced logout at deploy (every v1 cookie becomes BadSignature). The
forced re-authentication is acceptable in private beta; it is the
mechanism by which the new sessions-table check becomes mandatory.

Bucket A A3 — secret split. Reads ``SESSION_SECRET`` for cookie signing
when present; falls back to ``APP_SECRET`` for backwards compatibility.
A leaked SESSION_SECRET still allows cookie forgery, but no longer
decrypts the data-at-rest key (which lives under ``DATA_ENCRYPTION_KEY``
in ``app/services/crypto.py``). One secret, one job.

Legacy v1 decoders (``encode_account`` / ``decode_account``) are
retained on the v1 salt as a *one-time fallback* for any cookies in
flight at the moment of the cutover deploy. They are scheduled for
removal in a follow-up commit once the cutover settles (no v1 cookies
remain).
"""

import logging
import os

from itsdangerous import BadSignature, URLSafeSerializer

from app.config import settings

log = logging.getLogger(__name__)

COOKIE_NAME = "ja_session"


def _session_secret() -> str:
    """Return SESSION_SECRET if set, else fall back to APP_SECRET."""
    sec = os.environ.get("SESSION_SECRET", "")
    if sec:
        return sec
    return settings.app_secret


# v2 — payload is {"session_id": <uuid str>}; cookie resolves to an
# auth_sessions row instead of an account_id directly.
_session_ser = URLSafeSerializer(_session_secret(), salt="account-session-v2")

# v1 retained for the cutover settle window. Will be deleted in a
# follow-up commit once no v1 cookies remain in the wild.
_legacy_account_ser = URLSafeSerializer(_session_secret(), salt="account-session")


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


# ── Legacy v1 decoders (cutover settle window only) ────────────────────


def encode_account(account_id: str) -> str:
    """LEGACY (v1): sign + serialise account_id with the old salt.
    Retained for symmetry with decode_account during the cutover window.
    New writers MUST use encode_session()."""
    return _legacy_account_ser.dumps({"account_id": account_id})


def decode_account(token: str) -> str | None:
    """LEGACY (v1): verify + extract account_id from a v1 cookie.
    Returns None on BadSignature. Used ONLY by the cutover-window
    fallback in deps.current_account_id when a v2 decode fails. Removed
    once the deploy settles and no v1 cookies remain."""
    try:
        data = _legacy_account_ser.loads(token)
    except BadSignature:
        return None
    return data.get("account_id")
