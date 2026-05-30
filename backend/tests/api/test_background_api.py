"""Schema-validation and account-scoping tests for the background API (PR2).

CRUD round-trips run against Postgres in the (deferred) integration layer since
the models use PG-only types. Here we cover the pure validators and the
cross-account 404 guards, which are callable with a fake session.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.background import (
    CredentialIn,
    EducationIn,
    VolunteeringIn,
    delete_credential,
    delete_education,
    delete_volunteering,
    update_education,
)


# ── schema validation ────────────────────────────────────────────────────────
def test_credential_kind_must_be_certification_or_course() -> None:
    with pytest.raises(ValidationError):
        CredentialIn(kind="degree", name="X")


def test_credential_url_shape_validated() -> None:
    with pytest.raises(ValidationError):
        CredentialIn(kind="course", name="X", url="not a url")
    ok = CredentialIn(kind="certification", name="AWS SAA", url="aws.amazon.com/cert")
    assert ok.url == "aws.amazon.com/cert"


def test_education_requires_institution() -> None:
    with pytest.raises(ValidationError):
        EducationIn(institution="")


def test_volunteering_requires_organization() -> None:
    with pytest.raises(ValidationError):
        VolunteeringIn(organization="")
    ok = VolunteeringIn(organization="Red Cross", role="Coordinator")
    assert ok.organization == "Red Cross"


def test_delete_volunteering_rejects_other_account() -> None:
    db = _FakeDB(_Row(uuid4()))
    with pytest.raises(HTTPException) as ei:
        delete_volunteering(uuid4(), aid=uuid4(), db=db)
    assert ei.value.status_code == 404


# ── account-scoping guards ───────────────────────────────────────────────────
class _Row:
    def __init__(self, account_id: object) -> None:
        self.account_id = account_id


class _FakeDB:
    def __init__(self, row: object) -> None:
        self._row = row

    def get(self, _model: object, _id: object) -> object:
        return self._row


def test_update_education_rejects_other_account() -> None:
    db = _FakeDB(_Row(uuid4()))  # row owned by someone else
    with pytest.raises(HTTPException) as ei:
        update_education(uuid4(), EducationIn(institution="MIT"), aid=uuid4(), db=db)
    assert ei.value.status_code == 404


def test_delete_credential_rejects_other_account() -> None:
    db = _FakeDB(_Row(uuid4()))
    with pytest.raises(HTTPException) as ei:
        delete_credential(uuid4(), aid=uuid4(), db=db)
    assert ei.value.status_code == 404


def test_delete_education_missing_row_404() -> None:
    db = _FakeDB(None)
    with pytest.raises(HTTPException) as ei:
        delete_education(uuid4(), aid=uuid4(), db=db)
    assert ei.value.status_code == 404
