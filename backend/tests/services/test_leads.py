"""Unit tests for the segment-lead service (no DB).

The real INSERT + the `segment` CHECK run against Postgres in
tests/integration/test_leads_pg.py; here we cover the pure branches: field
trimming and empty-to-NULL normalization of message / source_page.
"""
from __future__ import annotations

from app.services import leads


class _FakeSession:
    def __init__(self) -> None:
        self.added: list = []
        self.flushed = False

    def add(self, obj) -> None:  # noqa: ANN001
        self.added.append(obj)

    def flush(self) -> None:
        self.flushed = True


def test_create_trims_and_keeps_fields() -> None:
    db = _FakeSession()
    row = leads.create_access_request(
        db,
        name="  Alice Coach  ",
        email="  alice@example.com ",
        segment="coach",
        message="  please add me  ",
        source_page="for-coaches",
    )
    assert row.name == "Alice Coach"
    assert row.email == "alice@example.com"
    assert row.segment == "coach"
    assert row.message == "please add me"
    assert row.source_page == "for-coaches"
    assert db.added == [row] and db.flushed


def test_blank_message_and_source_become_null() -> None:
    db = _FakeSession()
    row = leads.create_access_request(
        db, name="Bob", email="bob@co.com", segment="company", message="   ", source_page=""
    )
    assert row.message is None
    assert row.source_page is None
