"""AES-GCM encryption for API keys at rest.

Key derivation: SHA-256 of APP_SECRET → 32-byte key.
Format: 12-byte nonce || ciphertext || 16-byte tag (output of AESGCM.encrypt).
"""

import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import settings


def _key() -> bytes:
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
