"""Password hashing for self-hosted sign-in (scrypt, standard library only).

Format: ``scrypt$<n>$<r>$<p>$<salt b64>$<hash b64>``. The parameters travel
with the hash, so they can be raised later without breaking stored hashes.
scrypt from hashlib avoids a new dependency; n=2**15, r=8 is the OWASP
baseline for scrypt and costs about 32 MB and ~50 ms per check.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

MIN_LENGTH = 12
MAX_LENGTH = 256

_N = 2**15
_R = 8
_P = 1
_DKLEN = 32
_MAXMEM = 64 * 1024 * 1024


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=_DKLEN, maxmem=_MAXMEM
    )


def validate(password: str) -> str | None:
    """Return an error message, or None when the password is acceptable."""
    if len(password) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(password) > MAX_LENGTH:
        return f"Use at most {MAX_LENGTH} characters."
    return None


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _derive(password, salt, _N, _R, _P)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    """Constant-time check. False for a missing or malformed hash."""
    if not stored:
        # Spend about the same time as a real check, so a missing password
        # doesn't answer faster than a wrong one.
        _derive(password, b"\0" * 16, _N, _R, _P)
        return False
    try:
        scheme, n, r, p, salt_b64, hash_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(hash_b64)
        actual = _derive(password, base64.b64decode(salt_b64), int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)
