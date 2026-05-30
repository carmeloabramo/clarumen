"""Unit tests for the contact-detail fields on the account API (PR1).

Covers the `AccountUpdate` URL-shape validator and that `AccountMeOut.from_model`
carries the new phone/location/linkedin_url/website columns. Pure — no DB; the
PATCH round-trip itself is covered by the (deferred) Postgres integration layer
since the Account model uses Postgres-only column types.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.accounts import AccountMeOut, AccountUpdate
from app.models.account import Account


def test_accepts_valid_urls() -> None:
    u = AccountUpdate(linkedin_url="linkedin.com/in/jane", website="https://jane.dev")
    assert u.linkedin_url == "linkedin.com/in/jane"
    assert u.website == "https://jane.dev"


def test_rejects_url_without_dot() -> None:
    with pytest.raises(ValidationError):
        AccountUpdate(website="notaurl")


def test_rejects_url_with_space() -> None:
    with pytest.raises(ValidationError):
        AccountUpdate(linkedin_url="has space.com")


def test_empty_contact_strings_allowed() -> None:
    # Empty string is the "clear this field" signal — must validate.
    u = AccountUpdate(phone="", location="", linkedin_url="", website="")
    assert u.website == ""
    assert u.phone == ""


def test_account_me_out_maps_contact_fields() -> None:
    a = Account(
        id=uuid4(),
        email="x@y.com",
        name="Jane",
        phone="+1 555",
        location="New York, US",
        linkedin_url="linkedin.com/in/jane",
        website="jane.dev",
        is_admin=False,
        subscription_status="active",
        plan_tier="free",
        intent_path="",
        interface_language="en",
        cv_language="en",
    )
    out = AccountMeOut.from_model(a)
    assert out.phone == "+1 555"
    assert out.location == "New York, US"
    assert out.linkedin_url == "linkedin.com/in/jane"
    assert out.website == "jane.dev"
