from __future__ import annotations

import time

import pytest

from app.api import auth_local
from app.config import settings
from app.services import passwords


def test_hash_round_trip() -> None:
    h = passwords.hash_password("correct horse battery")
    assert h.startswith("scrypt$")
    assert passwords.verify_password("correct horse battery", h)
    assert not passwords.verify_password("wrong horse battery", h)


def test_hashes_are_salted() -> None:
    assert passwords.hash_password("same password!") != passwords.hash_password("same password!")


@pytest.mark.parametrize("stored", [None, "", "bcrypt$x", "scrypt$1$2", "scrypt$a$b$c$d$e"])
def test_missing_or_malformed_hash_never_matches(stored) -> None:
    assert not passwords.verify_password("anything at all", stored)


def test_validate_length() -> None:
    assert passwords.validate("short") is not None
    assert passwords.validate("x" * 12) is None
    assert passwords.validate("x" * 300) is not None


@pytest.fixture()
def google_client(monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "google_client_secret", "secret")


def _claims(**over):
    base = {
        "iss": "https://accounts.google.com",
        "aud": "cid.apps.googleusercontent.com",
        "exp": time.time() + 300,
        "nonce": "n1",
        "email_verified": True,
        "sub": "123",
        "email": "Me@Example.com",
    }
    base.update(over)
    return base


def test_google_claims_ok(google_client) -> None:
    assert auth_local.check_google_claims(_claims(), nonce="n1") == ("123", "me@example.com")


@pytest.mark.parametrize(
    "over",
    [
        {"iss": "https://evil.example"},
        {"aud": "someone-else"},
        {"exp": time.time() - 10},
        {"nonce": "other"},
        {"email_verified": False},
        {"sub": ""},
    ],
)
def test_google_claims_rejected(google_client, over) -> None:
    with pytest.raises(ValueError):
        auth_local.check_google_claims(_claims(**over), nonce="n1")


def test_id_token_payload_decoding() -> None:
    import base64
    import json

    payload = base64.urlsafe_b64encode(json.dumps({"sub": "1"}).encode()).rstrip(b"=").decode()
    assert auth_local._id_token_claims(f"h.{payload}.s") == {"sub": "1"}
    with pytest.raises(ValueError):
        auth_local._id_token_claims("not-a-jwt")
