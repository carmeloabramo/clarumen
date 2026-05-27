"""AES-GCM encryption for data at rest (Bucket A A3 — secret split).

Pre-Bucket-A this module derived its key from APP_SECRET, sharing the same
secret as the session-cookie signer. The risk class: a single APP_SECRET
leak compromised both cookie forgery AND every stored encrypted blob.

Post-Bucket-A the data key derives from a separate ``DATA_ENCRYPTION_KEY``
environment variable. The cookie signer reads ``SESSION_SECRET``
(``app/services/session.py``). Each secret does exactly one job; a leak
of one no longer compromises the other.

**Backwards compatibility**: when ``DATA_ENCRYPTION_KEY`` is unset, the
module falls back to ``APP_SECRET`` so existing deployments keep working.
A WARNING is logged on every call in the fallback path so the operator
notices. Remove ``APP_SECRET`` from your environment only AFTER you've
provisioned both new variables — see ``docs/06-auth.md`` cutover runbook.

**No re-encryption migration is required** because as of the secret-split
ship there are zero callers of ``encrypt()`` / ``decrypt()`` in the
codebase. The module is infrastructure ahead of its first user. When the
first caller lands, it will read ``DATA_ENCRYPTION_KEY`` directly with no
APP_SECRET dependency.

Key derivation: SHA-256 of the source secret → 32-byte AES key.
Format: 12-byte nonce || ciphertext || 16-byte tag (output of AESGCM.encrypt).
"""

import hashlib
import logging
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import settings

log = logging.getLogger(__name__)


def _key() -> bytes:
    """Derive the 32-byte AES key from DATA_ENCRYPTION_KEY, with
    APP_SECRET fallback for backwards compatibility."""
    data_key = os.environ.get("DATA_ENCRYPTION_KEY", "")
    if data_key:
        return hashlib.sha256(data_key.encode("utf-8")).digest()
    # Backwards-compat fallback. Log loudly so the operator notices.
    log.warning(
        "crypto: DATA_ENCRYPTION_KEY unset, falling back to APP_SECRET. "
        "Set DATA_ENCRYPTION_KEY in .env before public launch (docs/06-auth.md)."
    )
    return hashlib.sha256(settings.app_secret.encode("utf-8")).digest()


def encrypt(plaintext: str) -> bytes:
    if not plaintext:
        return b""
    aes = AESGCM(_key())
    nonce = os.urandom(12)
    ct = aes.encrypt(nonce, plaintext.encode("utf-8"), None)
    return nonce + ct


def decrypt(blob: bytes) -> str:
    if not blob:
        return ""
    aes = AESGCM(_key())
    nonce, ct = blob[:12], blob[12:]
    return aes.decrypt(nonce, ct, None).decode("utf-8")
