"""Real-Postgres integration tests for access_requests.

The `segment` CHECK constraint and the gen_random_uuid() default don't reproduce
on SQLite, so these are CI-only (marker `pg_integration`). Assumes migrations
applied (head 0176).
"""
from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.models.access_request import AccessRequest
from app.services import leads

pytestmark = pytest.mark.pg_integration


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
        s.rollback()
    finally:
        s.close()


def _cleanup(db, row_id) -> None:
    row = db.get(AccessRequest, row_id)
    if row is not None:
        db.delete(row)
        db.commit()


def test_insert_assigns_id_and_persists(db) -> None:
    row = leads.create_access_request(
        db, name="IT Coach", email="it-coach@example.com", segment="coach",
        message="hi", source_page="for-coaches",
    )
    db.commit()
    assert row.id is not None
    fetched = db.get(AccessRequest, row.id)
    assert fetched is not None and fetched.segment == "coach" and fetched.created_at is not None
    _cleanup(db, row.id)


def test_invalid_segment_is_rejected_by_check(db) -> None:
    db.add(AccessRequest(name="X", email="x@y.com", segment="recruiter"))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()
