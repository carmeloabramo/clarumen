"""Spend-anomaly paging (`spend_anomaly.check_and_flag` → `mailer`).

Detection has existed since Bucket B B8; notification has not. `/admin/moderation`
only surfaces a flag to someone who opens it, and nobody opens it at 3am because
they do not know to. This wires the page.

The properties worth pinning are about *ordering and isolation*, not content:

1. The page fires **after** `db.commit()`. The `auth_events` row is the durable
   record; a Resend outage must never cost us the flag.
2. A mail failure is caught **separately** from the detector's own try/except.
   "Flagged, page undelivered" and "detection failed" are different incidents,
   and folding them together would make a Resend blip read as a broken detector.
3. No page when nothing tripped — the debounce bounds volume to 1/account/hour,
   but only if the call site respects the trip check.

Same MagicMock-session style as `test_spend_anomaly.py`; no DB, no network.
"""

from __future__ import annotations

from collections import deque
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.services.spend_anomaly import check_and_flag


def _make_db_stub(scalar_queue: list[object]) -> MagicMock:
    q = deque(scalar_queue)

    def _execute(*_args, **_kwargs):
        value = q.popleft()
        return SimpleNamespace(
            scalar_one_or_none=lambda: value,
            scalar_one=lambda: value,
        )

    db = MagicMock()
    db.execute.side_effect = _execute
    return db


@pytest.fixture
def _cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.budget._load_config", lambda _: (0, 10_000))


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Capture calls to the alert sender instead of hitting Resend."""
    calls: list[dict] = []
    monkeypatch.setattr(
        "app.services.mailer.send_spend_anomaly_alert",
        lambda **kw: calls.append(kw),
    )
    return calls


class TestPageIsSent:
    def test_ratio_trip_pages_the_founder(self, monkeypatch, _cap, sent) -> None:
        aid = uuid4()
        check_and_flag(_make_db_stub([None, 4000, 6000]), account_id=aid, request_id="r")

        assert len(sent) == 1
        page = sent[0]
        assert page["account_id"] == str(aid)
        assert page["trip_reason"] == "ratio"
        assert page["s_1h_cents"] == 4000
        assert page["s_24h_cents"] == 6000
        assert page["daily_cap_cents"] == 10_000

    def test_cap_trip_pages_with_its_own_reason(self, monkeypatch, _cap, sent) -> None:
        """The two reasons tell different stories — a burst reads as a
        compromised session, a slow burn may be legitimate heavy use. The
        reason has to survive to the inbox or the distinction is lost."""
        check_and_flag(_make_db_stub([None, 100, 6000]), account_id=uuid4(), request_id="r")

        assert len(sent) == 1 and sent[0]["trip_reason"] == "cap_50pct"

    def test_no_page_when_nothing_tripped(self, monkeypatch, _cap, sent) -> None:
        # (25, 255): within the 3x ratio and under half the 10_000 cap. Same
        # values `test_check_and_flag_no_emit_when_under_thresholds` uses.
        check_and_flag(_make_db_stub([None, 25, 255]), account_id=uuid4(), request_id="r")
        assert sent == []

    def test_no_page_when_debounced(self, monkeypatch, _cap, sent) -> None:
        """The hour-long debounce is the only thing bounding mail volume. If a
        page could outrun it, a sustained burn would send 30+ mails an hour."""
        check_and_flag(_make_db_stub([uuid4()]), account_id=uuid4(), request_id="r")
        assert sent == []


class TestPageCannotHarmTheFlag:
    def test_page_is_sent_after_commit(self, monkeypatch, _cap) -> None:
        """Ordering matters: the durable record must land first. Asserted by
        recording the sequence rather than by trusting the source order."""
        order: list[str] = []
        db = _make_db_stub([None, 4000, 6000])
        db.commit.side_effect = lambda: order.append("commit")
        monkeypatch.setattr(
            "app.services.mailer.send_spend_anomaly_alert",
            lambda **_kw: order.append("page"),
        )

        check_and_flag(db, account_id=uuid4(), request_id="r")

        assert order == ["commit", "page"], "the flag must be committed before paging"

    def test_mail_failure_does_not_roll_back_the_flag(self, monkeypatch, _cap) -> None:
        """The whole point of committing first. A Resend outage during an
        actual spend attack must not also erase the evidence of it."""
        db = _make_db_stub([None, 4000, 6000])
        monkeypatch.setattr(
            "app.services.mailer.send_spend_anomaly_alert",
            MagicMock(side_effect=RuntimeError("resend is down")),
        )

        check_and_flag(db, account_id=uuid4(), request_id="r")

        db.add.assert_called_once()
        db.commit.assert_called_once()
        db.rollback.assert_not_called()

    def test_mail_failure_never_propagates(self, monkeypatch, _cap) -> None:
        """`check_and_flag` is a sidecar inside `_record_usage`, on the request
        path. It must not be able to fail a user's LLM call."""
        monkeypatch.setattr(
            "app.services.mailer.send_spend_anomaly_alert",
            MagicMock(side_effect=RuntimeError("resend is down")),
        )
        check_and_flag(_make_db_stub([None, 4000, 6000]), account_id=uuid4(), request_id="r")

    def test_mail_failure_is_logged_as_page_failure_not_detector_failure(
        self, monkeypatch, _cap, caplog
    ) -> None:
        """Distinct log lines for distinct incidents. If both used the outer
        handler's message, a Resend blip would page-and-log as though the
        anomaly detector itself had broken."""
        monkeypatch.setattr(
            "app.services.mailer.send_spend_anomaly_alert",
            MagicMock(side_effect=RuntimeError("resend is down")),
        )
        with caplog.at_level("WARNING"):
            check_and_flag(_make_db_stub([None, 4000, 6000]), account_id=uuid4(), request_id="r")

        assert "page failed to send" in caplog.text
        assert "check_and_flag failed" not in caplog.text



class TestAlertCopyIsAccurate:
    """The 2026-08-22 firing exposed three false statements in this mail.
    Pinned here because copy has no compiler and these were all wrong in ways
    that read as fine.
    """

    def _render(self, monkeypatch: pytest.MonkeyPatch, **overrides) -> str:
        from app.services import mailer

        captured: dict = {}
        monkeypatch.setattr(
            mailer, "_send",
            lambda to, subject, html, text, *, what: captured.update(text=text, html=html),
        )
        monkeypatch.setattr(mailer.settings, "founder_email", "ops@example.test")
        kwargs = dict(
            account_id="1b1f0abb-388e-4d95-9601-960f56f0bd0f",
            trip_reason="ratio", s_1h_cents=17, s_24h_cents=46,
            daily_cap_cents=0, base_url="https://clarumen.com",
        )
        kwargs.update(overrides)
        mailer.send_spend_anomaly_alert(**kwargs)
        return captured["text"]

    def test_amounts_are_usd_not_eur(self, monkeypatch) -> None:
        """`agents/pricing.py` is denominated in USD ("Opus 4.x = $5/$25 per 1M
        tokens"), so cost_cents is USD cents and /admin/settings labels the caps
        "$". The first shipped version said EUR — immaterial at $0.17, not
        immaterial at $200, and wrong either way in a financial alert."""
        body = self._render(monkeypatch)
        assert "$0.17" in body and "$0.46" in body
        assert "EUR" not in body

    def test_no_cap_warns_instead_of_reassuring(self, monkeypatch) -> None:
        """The worst of the three. `budget.check` returns early when both limits
        are 0, so with no cap there is no circuit breaker — but the mail said
        one was still stopping spend. A missing cap is MORE urgent to surface."""
        body = self._render(monkeypatch, daily_cap_cents=0)
        assert "no spend ceiling at all" in body
        assert "none (unlimited)" in body
        assert "still stops spend at the cap" not in body

    def test_configured_cap_states_the_breaker_is_active(self, monkeypatch) -> None:
        body = self._render(monkeypatch, daily_cap_cents=10_000)
        assert "still stops spend at the cap" in body
        assert "no spend ceiling at all" not in body
        assert "$100.00" in body

    def test_ratio_reading_does_not_assert_compromise(self, monkeypatch) -> None:
        """The ratio test is scale-free, so asserting "compromised session" on
        every firing is wrong most of the time and teaches the reader to
        discount the alert. State the shape; let the numbers carry severity."""
        body = self._render(monkeypatch, trip_reason="ratio")
        assert "ordinary heavy use" in body
        assert not body.startswith("Consistent with a compromised session")
