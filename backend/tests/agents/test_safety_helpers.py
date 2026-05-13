"""Unit tests for the pure helpers in app.agents.safety.

Country-routing and template rendering for crisis_message — no API calls.
Run in default CI. The real-API distress detection tests live in
tests/evals/test_safety.py behind the @pytest.mark.eval marker.
"""

from __future__ import annotations

from app.agents.safety import crisis_message


class TestCrisisMessage:
    def test_default_message_when_no_country(self) -> None:
        msg = crisis_message()
        assert "findahelpline.com" in msg
        assert "career-coaching tool" in msg
        assert "pausing our session" in msg

    def test_italy_resource_routing(self) -> None:
        msg = crisis_message("IT")
        assert "Telefono Amico" in msg
        assert "Telefono Azzurro" in msg

    def test_uk_routing(self) -> None:
        msg = crisis_message("GB")
        assert "Samaritans" in msg
        assert "116 123" in msg

    def test_us_routing(self) -> None:
        msg = crisis_message("US")
        assert "988" in msg

    def test_netherlands_routing(self) -> None:
        msg = crisis_message("NL")
        assert "113" in msg

    def test_unknown_country_falls_back_to_default(self) -> None:
        msg = crisis_message("ZZ")
        assert "findahelpline.com" in msg

    def test_country_code_case_insensitive(self) -> None:
        assert crisis_message("it") == crisis_message("IT")

    def test_none_country_is_default(self) -> None:
        assert crisis_message(None) == crisis_message()
