"""Inbound segment-lead capture (smoke-test for the /for-coaches + /for-companies
marketing pages).

`create_access_request` is the single write path: it records the lead row. The
row is the source of truth — the API endpoint emails the founder separately and
best-effort, so an email outage never loses a lead. Caller commits (mirrors
`services/invites.py`).
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.access_request import AccessRequest

VALID_SEGMENTS = ("coach", "company")


def create_access_request(
    db: Session,
    *,
    name: str,
    email: str,
    segment: str,
    message: str | None = None,
    source_page: str | None = None,
) -> AccessRequest:
    """Persist a segment lead. Returns the flushed row (id assigned). The caller
    commits so the row lands in the same transaction it controls."""
    row = AccessRequest(
        name=name.strip(),
        email=email.strip(),
        segment=segment,
        message=(message or "").strip() or None,
        source_page=(source_page or "").strip() or None,
    )
    db.add(row)
    db.flush()  # assign id for the caller / notification
    return row
