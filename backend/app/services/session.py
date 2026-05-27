"""Signed-cookie session: account cookie (30d).

Bucket A A3 — secret split. Reads ``SESSION_SECRET`` for cookie signing
when present; falls back to ``APP_SECRET`` for backwards compatibility.
A leaked SESSION_SECRET still allows cookie forgery, but no longer
decrypts the data-at-rest key (which now lives under ``DATA_ENCRYPTION_KEY``
in ``app/services/crypto.py``). One secret, one job.

**Cutover note**: rotating SESSION_SECRET invalidates every active session
(every signed cookie becomes BadSignature). To avoid a forced logout
during the transition, set ``SESSION_SECRET=<current APP_SECRET value>``
on first cutover so existing cookies keep verifying. The split is
defence-in-depth, not a forced rotation; rotate intentionally later.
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


_account_ser = URLSafeSerializer(_session_secret(), salt="account-session")


def encode_account(account_id: str) -> str:
    return _account_ser.dumps({"account_id": account_id})


def decode_account(token: str) -> str | None:
    try:
        data = _account_ser.loads(token)
    except BadSignature:
        return None
    return data.get("account_id")
