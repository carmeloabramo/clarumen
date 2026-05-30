"""Tests for the change-email flow (PR3).

Schema validation + the early guard branches of the request handler that run
before any rate-limit / email side effect. The full request/confirm round-trip
(token issue, session revocation, identity swap) runs against Postgres in the
integration layer.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.auth import (
    EmailChangeConfirmBody,
    EmailChangeRequestBody,
    request_email_change,
)


def test_request_body_requires_valid_email() -> None:
    with pytest.raises(ValidationError):
        EmailChangeRequestBody(new_email="not-an-email")


def test_confirm_body_rejects_empty_token() -> None:
    with pytest.raises(ValidationError):
        EmailChangeConfirmBody(token="")


class _Acct:
    def __init__(self, email: str) -> None:
        self.email = email
        self.interface_language = "en"


class _DB:
    def __init__(self, acct: object) -> None:
        self._a = acct

    def get(self, _model: object, _id: object) -> object:
        return self._a


class _Sess:
    """Stand-in AuthSession: carries account_id + created_at for the step-up check."""

    def __init__(self, *, age: timedelta = timedelta(minutes=5)) -> None:
        self.account_id = uuid4()
        self.created_at = datetime.now(UTC) - age


class _ExplodingDB:
    """DB stub that fails if `.get` is touched — enforces that the stale-session
    guard exits BEFORE any DB access, rather than implicitly relying on it."""

    def get(self, _model: object, _id: object) -> object:
        raise AssertionError("reauth guard must reject before any DB access")


def test_request_requires_recent_reauth() -> None:
    # A stale session is rejected before any other work (step-up, P2).
    body = EmailChangeRequestBody(new_email="new@example.com")
    with pytest.raises(HTTPException) as ei:
        request_email_change(
            body, request=None, current=_Sess(age=timedelta(hours=2)), db=_ExplodingDB()  # type: ignore[arg-type]
        )
    assert ei.value.status_code == 403
    assert ei.value.detail == "reauth_required"


def test_reauth_window_boundary() -> None:
    # Just inside the 1h window passes the guard (reaches the 404 on _DB(None));
    # at/over the window is rejected with 403. Pins the > vs >= edge behaviour.
    body = EmailChangeRequestBody(new_email="new@example.com")
    fresh = _Sess(age=timedelta(minutes=59))
    with pytest.raises(HTTPException) as passed:
        request_email_change(body, request=None, current=fresh, db=_DB(None))  # type: ignore[arg-type]
    assert passed.value.status_code == 404  # passed reauth, failed later on missing account

    stale = _Sess(age=timedelta(hours=1, seconds=1))
    with pytest.raises(HTTPException) as blocked:
        request_email_change(body, request=None, current=stale, db=_ExplodingDB())  # type: ignore[arg-type]
    assert blocked.value.status_code == 403


def test_request_rejects_changing_to_current_email() -> None:
    db = _DB(_Acct("me@example.com"))
    body = EmailChangeRequestBody(new_email="me@example.com")
    with pytest.raises(HTTPException) as ei:
        request_email_change(body, request=None, current=_Sess(), db=db)  # type: ignore[arg-type]
    assert ei.value.status_code == 400


def test_request_404_when_account_missing() -> None:
    db = _DB(None)
    body = EmailChangeRequestBody(new_email="new@example.com")
    with pytest.raises(HTTPException) as ei:
        request_email_change(body, request=None, current=_Sess(), db=db)  # type: ignore[arg-type]
    assert ei.value.status_code == 404
