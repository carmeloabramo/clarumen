"""AES-GCM encryption for data at rest (Bucket A A3 — secret split).

Pre-Bucket-A this module derived its key from APP_SECRET, sharing the same
secret as the session-cookie signer. The risk class: a single APP_SECRET
leak compromised both cookie forgery AND every stored encrypted blob.

Post-Bucket-A the data key derives from a separate ``DATA_ENCRYPTION_KEY``
environment variable. The cookie signer reads ``SESSION_SECRET``
(``app/services/session.py``). Each secret does exactly one job; a leak
of one no longer compromises the other.

The ``APP_SECRET`` fallback was removed 2026-06-10 (improvement report
P1-2): ``DATA_ENCRYPTION_KEY`` is now a required ``Settings`` field, so a
deployment without it fails at boot instead of silently sharing the
session secret.

**No re-encryption migration was required** because there are zero
callers of ``encrypt()`` / ``decrypt()`` in the codebase. The module is
infrastructure ahead of its first user.

Key derivation: SHA-256 of the source secret → 32-byte AES key.
Format: 12-byte nonce || ciphertext || 16-byte tag (output of AESGCM.encrypt).
"""

import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import settings


def _key() -> bytes:
    """Derive the 32-byte AES key from DATA_ENCRYPTION_KEY."""
    return hashlib.sha256(settings.data_encryption_key.encode("utf-8")).digest()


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
