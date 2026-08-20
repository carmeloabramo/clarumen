"""Unit tests for the pure helpers in app.agents.safety.

Crisis-message localization has two independent axes (see safety.py):
- `language` (accounts.interface_language) → empathetic template body +
  findahelpline.com pointer.
- `location` (accounts.location) → national helpline block, ONLY when a
  country is confidently derivable; otherwise findahelpline.com alone.

The 2026-08-13 wrong-country incident (an Amsterdam user on English UI handed
UK + US helplines) drove the split: national numbers must key on location, not
language. These tests lock that contract in. No API calls — run in default CI.
The real-API distress detection tests live in tests/evals/test_safety.py behind
the @pytest.mark.eval marker.
"""

from __future__ import annotations

from app.agents.safety import _derive_country, crisis_message


class TestDeriveCountry:
    def test_bare_city_resolves(self) -> None:
        assert _derive_country("Amsterdam") == "NL"
        assert _derive_country("London") == "GB"
        assert _derive_country("New York") == "US"
        assert _derive_country("Dublin") == "IE"
        assert _derive_country("Paris") == "FR"

    def test_city_plus_country_resolves(self) -> None:
        assert _derive_country("Amsterdam, Netherlands") == "NL"
        assert _derive_country("London, UK") == "GB"
        assert _derive_country("Milano, Italia") == "IT"
        assert _derive_country("Barcelona, Spain") == "ES"

    def test_case_and_diacritic_insensitive(self) -> None:
        assert _derive_country("AMSTERDAM") == "NL"
        assert _derive_country("españa") == "ES"
        assert _derive_country("España") == "ES"

    def test_none_and_empty_yield_none(self) -> None:
        assert _derive_country(None) is None
        assert _derive_country("") is None

    def test_unknown_location_yields_none(self) -> None:
        assert _derive_country("Remote") is None
        assert _derive_country("Somewhere over the rainbow") is None

    def test_cross_country_clash_yields_none(self) -> None:
        # Conservative rule: two distinct countries implicated → no confident
        # answer → None (so crisis_message shows findahelpline.com alone rather
        # than a wrong national number).
        assert _derive_country("Paris and London") is None
        assert _derive_country("split between Madrid and Rome") is None

    def test_substring_does_not_falsely_match(self) -> None:
        # Word-boundary matching: "uk" must not match inside "Waukesha", and
        # "cork" must not match inside "corkscrew avenue".
        assert _derive_country("Waukesha") is None


class TestCrisisMessageLanguageAxis:
    def test_default_message_when_no_args(self) -> None:
        msg = crisis_message()
        assert "findahelpline.com" in msg
        assert "career-coaching tool" in msg  # English template body
        assert "pausing our session" in msg

    def test_italian_template_and_pointer(self) -> None:
        msg = crisis_message("it")
        assert "Sono uno strumento" in msg  # IT template body
        assert "findahelpline.com" in msg
        assert "ovunque tu sia" in msg  # IT findahelpline pointer

    def test_spanish_template_and_pointer(self) -> None:
        msg = crisis_message("es")
        assert "coaching profesional" in msg  # ES template body
        assert "findahelpline.com" in msg

    def test_french_template_and_pointer(self) -> None:
        msg = crisis_message("fr")
        assert "coaching de carrière" in msg  # FR template body
        assert "findahelpline.com" in msg

    def test_unknown_language_falls_back_to_english_template(self) -> None:
        # "nl"/"de"/"pt" aren't in _TEMPLATES — the English template + English
        # findahelpline pointer render; location (if any) still drives numbers.
        msg = crisis_message("nl")
        assert "findahelpline.com" in msg
        assert "career-coaching tool" in msg

    def test_language_case_insensitive(self) -> None:
        assert crisis_message("IT") == crisis_message("it")
        assert crisis_message("EN") == crisis_message("en")

    def test_locale_tag_normalized_to_base(self) -> None:
        assert crisis_message("en-GB") == crisis_message("en")
        assert crisis_message("it-IT") == crisis_message("it")

    def test_none_and_empty_are_default(self) -> None:
        assert crisis_message(None) == crisis_message()
        assert crisis_message("") == crisis_message()


class TestCrisisMessageLocationAxis:
    def test_no_location_shows_only_findahelpline(self) -> None:
        # Behaviour change from the language-keyed era: without a location we
        # no longer guess national numbers. English UI + no location must NOT
        # surface UK/US numbers.
        msg = crisis_message("en")
        assert "findahelpline.com" in msg
        assert "Samaritans" not in msg
        assert "988" not in msg

    def test_amsterdam_regression_gets_dutch_line_not_uk_us(self) -> None:
        # THE incident: Amsterdam user, English UI. Must get the Dutch line and
        # must NOT get the UK/US numbers that the old language-keyed map served.
        msg = crisis_message("en", location="Amsterdam")
        assert "113" in msg
        assert "Zelfmoordpreventie" in msg
        assert "findahelpline.com" in msg
        assert "career-coaching tool" in msg  # template still in English
        assert "Samaritans" not in msg
        assert "988" not in msg

    def test_uk_location_gets_samaritans(self) -> None:
        msg = crisis_message("en", location="London")
        assert "Samaritans" in msg
        assert "116 123" in msg
        assert "988" not in msg  # not a US user

    def test_us_location_gets_988(self) -> None:
        msg = crisis_message("en", location="New York")
        assert "988" in msg
        assert "Samaritans" not in msg

    def test_ireland_location_gets_samaritans(self) -> None:
        msg = crisis_message("en", location="Dublin")
        assert "Samaritans" in msg
        assert "116 123" in msg

    def test_italian_ui_and_italian_location(self) -> None:
        msg = crisis_message("it", location="Milano")
        assert "Telefono Amico" in msg
        assert "Telefono Azzurro" in msg
        assert "Sono uno strumento" in msg  # IT template
        assert "findahelpline.com" in msg

    def test_findahelpline_leads_the_resource_block(self) -> None:
        # Contract: findahelpline.com is shown FIRST, national block after.
        msg = crisis_message("en", location="Amsterdam")
        assert msg.index("findahelpline.com") < msg.index("Zelfmoordpreventie")

    def test_unknown_location_shows_only_findahelpline(self) -> None:
        msg = crisis_message("en", location="Remote (EU)")
        assert "findahelpline.com" in msg
        assert "Samaritans" not in msg
        assert "988" not in msg
        assert "Zelfmoordpreventie" not in msg

    def test_ambiguous_location_shows_only_findahelpline(self) -> None:
        msg = crisis_message("en", location="Paris and London")
        assert "findahelpline.com" in msg
        assert "Samaritans" not in msg
        assert "3114" not in msg
