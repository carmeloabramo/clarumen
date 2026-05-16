"""Unit tests for the pure helpers in app.agents.safety.

Language-routing and template rendering for crisis_message — no API calls.
The original test suite was keyed on country codes ("GB", "US", "NL"); the
Round 2 audit fix (commit 5aa9ae5) changed the routing key from country to
interface language (en/it/es/fr) since language is the proxy we have. Tests
now exercise the new contract.

Run in default CI. The real-API distress detection tests live in
tests/evals/test_safety.py behind the @pytest.mark.eval marker.
"""

from __future__ import annotations

from app.agents.safety import crisis_message


class TestCrisisMessage:
    def test_default_message_when_no_language(self) -> None:
        msg = crisis_message()
        # findahelpline.com is woven into every language's resource block,
        # so it's the safest assertion for "the message rendered correctly".
        assert "findahelpline.com" in msg
        assert "career-coaching tool" in msg
        assert "pausing our session" in msg

    def test_english_routing(self) -> None:
        msg = crisis_message("en")
        # English resource block bundles UK Samaritans + US 988 +
        # findahelpline.com global pointer — all three should be present.
        assert "Samaritans" in msg
        assert "116 123" in msg
        assert "988" in msg

    def test_italian_routing(self) -> None:
        msg = crisis_message("it")
        assert "Telefono Amico" in msg
        assert "Telefono Azzurro" in msg
        assert "Sono uno strumento" in msg  # IT template body

    def test_spanish_routing(self) -> None:
        msg = crisis_message("es")
        assert "Teléfono de la Esperanza" in msg
        assert "024" in msg
        assert "coaching profesional" in msg  # ES template body

    def test_french_routing(self) -> None:
        msg = crisis_message("fr")
        assert "3114" in msg
        assert "SOS Amitié" in msg
        assert "coaching de carrière" in msg  # FR template body

    def test_unknown_language_falls_back_to_english(self) -> None:
        # "nl" / "de" / "pt" etc. aren't in _TEMPLATES — caller should get
        # the English template + the multilingual findahelpline.com pointer
        # so the message still renders without country numbers but with a
        # usable global fallback.
        msg = crisis_message("nl")
        assert "findahelpline.com" in msg
        assert "career-coaching tool" in msg  # English template body

    def test_language_code_case_insensitive(self) -> None:
        assert crisis_message("IT") == crisis_message("it")
        assert crisis_message("EN") == crisis_message("en")

    def test_locale_tag_normalized_to_base(self) -> None:
        # Locale tags like "en-GB" / "it-IT" / "fr-CA" should resolve to
        # the base language code — split on '-' and take the first part.
        assert crisis_message("en-GB") == crisis_message("en")
        assert crisis_message("it-IT") == crisis_message("it")
        assert crisis_message("fr-CA") == crisis_message("fr")

    def test_none_is_default(self) -> None:
        assert crisis_message(None) == crisis_message()

    def test_empty_string_is_default(self) -> None:
        # Defensive — `lang = (language or "en")` collapses None/empty/0 to
        # "en". Documented in the crisis_message docstring.
        assert crisis_message("") == crisis_message()
