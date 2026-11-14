"""Product-analytics event recording.

Single public helper, ``track()``. Opens its own SessionLocal so a transient
DB error in analytics never breaks the calling request. Same fire-and-forget
shape as ``app.agents.__init__.py::_record_usage``.

**Important contract for callers.** When the event corresponds to a row that
was just inserted/updated by the request, call ``track()`` *after* the
request's ``db.commit()``. Otherwise an event may be recorded for state that
later rolls back. Bare reads or already-committed actions can call from
anywhere.

Schema mirrors PostHog's event shape; see ``app.models.event.Event`` and
``backend/alembic/versions/0029_analytics_events.py`` for the field-by-field
rationale.
"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

# Imported for its registration side effect, not used directly: loading the
# Account model registers the `accounts` table in the shared SQLAlchemy
# metadata so the events.account_id FK resolves when track() flushes an Event.
# The worker process imports this module at startup but does NOT otherwise
# import Account, so without this the FIRST track() in a fresh worker raised
# NoReferencedTableError (events.account_id -> accounts). See models/__init__.py.
from app.models.account import Account  # noqa: F401

log = logging.getLogger(__name__)


def track(
    event: str,
    *,
    account_id: UUID | None = None,
    distinct_id: str | None = None,
    properties: dict[str, Any] | None = None,
) -> None:
    """Record one product-analytics event.

    Never raises. DB errors are swallowed and logged so analytics outages
    can't take down the calling request.

    If ``distinct_id`` is omitted but ``account_id`` is provided, the account
    UUID is stringified into ``distinct_id`` automatically. This keeps the
    column populated so a future PostHog migration can ``identify()`` cleanly.
    """
    from app.db import SessionLocal
    from app.models.event import Event

    if distinct_id is None and account_id is not None:
        distinct_id = str(account_id)

    session = SessionLocal()
    try:
        # Demo mode: sample accounts generate no analytics, so the funnel,
        # surface usage and admin metrics only ever describe real people.
        if account_id is not None:
            from app.models.account import Account

            acct = session.get(Account, account_id)
            if getattr(acct, "is_demo", False) is True:
                return
        session.add(
            Event(
                distinct_id=distinct_id,
                account_id=account_id,
                event=event,
                properties=properties or {},
            )
        )
        session.commit()
    except Exception:
        log.warning("analytics.track failed", exc_info=True)
        session.rollback()
    finally:
        session.close()
