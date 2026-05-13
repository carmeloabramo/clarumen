"""Tests for app.services.analytics.track().

The contract under test:

1. Happy path: an Event row is added with the right fields and committed.
2. Missing distinct_id auto-derives from account_id (so PostHog-style merge
   works once anonymous tracking lands).
3. DB errors are swallowed silently — analytics never breaks the request.
4. properties=None defaults to an empty dict (server-side default is JSONB
   '{}' but we pass dict() so SQLAlchemy doesn't send NULL).

SessionLocal is mocked the same way `test_call.py` mocks Anthropic — patch
the module-level binding inside the helper at import time.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.services.analytics import track


def _patch_session() -> tuple:
    """Return (patches, session, added) — `added` is the list captured by
    `session.add` so tests can assert on what got persisted."""
    session = MagicMock()
    added: list = []
    session.add.side_effect = lambda obj: added.append(obj)
    return session, added


class TestTrackHappyPath:
    def test_records_event_with_all_fields(self) -> None:
        session, added = _patch_session()
        with patch("app.db.SessionLocal", return_value=session):
            acc = uuid4()
            prof = uuid4()
            track(
                "job_created",
                account_id=acc,
                profile_id=prof,
                properties={"has_source_url": True},
            )
        assert len(added) == 1
        row = added[0]
        assert row.event == "job_created"
        assert row.account_id == acc
        assert row.profile_id == prof
        assert row.distinct_id == str(acc)  # auto-derived
        assert row.properties == {"has_source_url": True}
        session.commit.assert_called_once()
        session.close.assert_called_once()

    def test_explicit_distinct_id_wins_over_account(self) -> None:
        session, added = _patch_session()
        with patch("app.db.SessionLocal", return_value=session):
            track(
                "$pageview",
                account_id=uuid4(),
                distinct_id="anon-cookie-uuid",
            )
        assert added[0].distinct_id == "anon-cookie-uuid"

    def test_properties_defaults_to_empty_dict(self) -> None:
        session, added = _patch_session()
        with patch("app.db.SessionLocal", return_value=session):
            track("login_completed", account_id=uuid4())
        assert added[0].properties == {}


class TestTrackFailsSilently:
    def test_commit_error_swallowed(self) -> None:
        session = MagicMock()
        session.commit.side_effect = RuntimeError("db died")
        with patch("app.db.SessionLocal", return_value=session):
            # Must not raise.
            track("job_created", account_id=uuid4())
        # Rollback + close still happen.
        session.rollback.assert_called_once()
        session.close.assert_called_once()

    def test_add_error_swallowed(self) -> None:
        session = MagicMock()
        session.add.side_effect = RuntimeError("constraint violation")
        with patch("app.db.SessionLocal", return_value=session):
            track("job_created", account_id=uuid4())
        session.rollback.assert_called_once()
        session.close.assert_called_once()


class TestTrackAnonymous:
    def test_no_account_no_auto_distinct_id(self) -> None:
        """Anonymous events leave distinct_id as whatever the caller passed."""
        session, added = _patch_session()
        with patch("app.db.SessionLocal", return_value=session):
            track("$pageview", distinct_id="anon-1234", properties={"url": "/"})
        row = added[0]
        assert row.account_id is None
        assert row.distinct_id == "anon-1234"

    def test_no_account_no_distinct_id_both_none(self) -> None:
        """Degenerate but allowed: an event with neither identifier still
        records (useful for ops events like 'cron_ran')."""
        session, added = _patch_session()
        with patch("app.db.SessionLocal", return_value=session):
            track("system_heartbeat")
        row = added[0]
        assert row.account_id is None
        assert row.distinct_id is None
