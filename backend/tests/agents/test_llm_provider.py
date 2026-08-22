"""Unit tests for the A2 provider abstraction (anthropic <-> bedrock swap).

No network: client construction is local, and resolve_model / llm_configured are
pure. The live end-to-end proof against real Bedrock lives outside the suite
(scratchpad a2_live.py, run during the cloud migration).
"""

from __future__ import annotations

import pytest
from anthropic import Anthropic, AnthropicBedrock

from app import agents


@pytest.fixture
def bedrock_mode(monkeypatch):
    monkeypatch.setattr(agents.settings, "llm_provider", "bedrock")
    monkeypatch.setattr(agents.settings, "aws_region", "eu-central-1")
    monkeypatch.setattr(agents.settings, "aws_access_key_id", "AKIA_test")
    monkeypatch.setattr(agents.settings, "aws_secret_access_key", "secret_test")


def test_resolve_model_is_noop_on_direct_api(monkeypatch):
    monkeypatch.setattr(agents.settings, "llm_provider", "anthropic")
    assert agents.resolve_model("claude-opus-4-8") == "claude-opus-4-8"


def test_resolve_model_maps_known_names_on_bedrock(bedrock_mode):
    assert agents.resolve_model("claude-opus-4-8") == "eu.anthropic.claude-opus-4-6-v1"
    assert agents.resolve_model("claude-sonnet-5") == "eu.anthropic.claude-sonnet-4-6"
    assert (
        agents.resolve_model("claude-haiku-4-5-20251001")
        == "eu.anthropic.claude-haiku-4-5-20251001-v1:0"
    )


def test_resolve_model_passes_through_bedrock_ids(bedrock_mode):
    eu = "eu.anthropic.claude-sonnet-4-6"
    assert agents.resolve_model(eu) == eu
    assert agents.resolve_model("anthropic.claude-opus-4-8") == "anthropic.claude-opus-4-8"


def test_resolve_model_unknown_falls_back_not_raises(bedrock_mode):
    # An unmapped logical name must not 400 on an unknown id — fall back.
    out = agents.resolve_model("claude-totally-unknown-9")
    assert out.startswith("eu.anthropic.")


def test_bedrock_model_map_env_override(bedrock_mode, monkeypatch):
    # Once Opus 4.8 is ungated, the whole map is overridable via env with no code change.
    monkeypatch.setenv(
        "LLM_BEDROCK_MODEL_MAP", '{"claude-opus-4-8": "eu.anthropic.claude-opus-4-8"}'
    )
    assert agents.resolve_model("claude-opus-4-8") == "eu.anthropic.claude-opus-4-8"
    # Untouched keys keep the default mapping.
    assert agents.resolve_model("claude-sonnet-5") == "eu.anthropic.claude-sonnet-4-6"


def test_llm_configured_direct_needs_key(monkeypatch):
    monkeypatch.setattr(agents.settings, "llm_provider", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-x")
    assert agents.llm_configured() is True
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert agents.llm_configured() is False


def test_llm_configured_true_in_bedrock_mode(bedrock_mode, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # no direct key needed
    assert agents.llm_configured() is True


def test_make_sync_client_selects_provider(monkeypatch, bedrock_mode):
    assert isinstance(agents.make_sync_client(), AnthropicBedrock)
    monkeypatch.setattr(agents.settings, "llm_provider", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert isinstance(agents.make_sync_client(), Anthropic)


class TestEuResidencyGuard:
    """Every Bedrock model id must select an EU **Geographic** inference profile.

    Verified against AWS's own documentation 2026-08-22: the `eu.` prefix picks a
    Geographic cross-Region inference profile, which AWS documents as "Data
    residency: Within geographic boundaries" and "Request routing: Routed within
    the geography". AWS also offers **Global** profiles (`global.` prefix) that
    route "worldwide" for roughly 10% less.

    That is the hazard these tests exist for. `LLM_BEDROCK_MODEL_MAP` overrides
    the map from an environment variable, so a `global.*` id could move every
    prompt outside the EU with no code change, no deploy and no review — while
    the DPIA, the privacy policy and the architecture docs all continue to claim
    EU residency. A cost optimisation is exactly how it would be introduced.
    """

    def test_every_default_mapping_is_an_eu_profile(self) -> None:
        offenders = {
            name: target
            for name, target in agents._BEDROCK_MODEL_MAP_DEFAULT.items()
            if not target.startswith("eu.")
        }
        assert not offenders, f"non-EU inference profile in the default map: {offenders}"

    def test_resolve_model_never_returns_a_non_eu_profile(self, bedrock_mode) -> None:
        """Includes the unmapped-name fallback path, which picks a default rather
        than raising — an easy place for a non-EU id to hide."""
        names = [*agents._BEDROCK_MODEL_MAP_DEFAULT, "some-model-nobody-mapped"]
        for name in names:
            assert agents.resolve_model(name).startswith("eu."), (
                f"{name!r} resolved outside the EU geography"
            )

    def test_env_override_cannot_smuggle_in_a_global_profile(
        self, bedrock_mode, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The override is the realistic attack surface: `global.` profiles are
        ~10% cheaper, so this is a plausible well-meaning change.

        This test documents CURRENT behaviour — the override IS honoured, so a
        global id would be used. It fails loudly if that stays true, because the
        residency claim in docs/18-dpia-draft.md depends on it not being.
        """
        monkeypatch.setenv(
            "LLM_BEDROCK_MODEL_MAP",
            '{"claude-opus-4-8": "global.anthropic.claude-opus-4-6-v1"}',
        )
        resolved = agents.resolve_model("claude-opus-4-8")
        assert resolved.startswith("eu."), (
            "LLM_BEDROCK_MODEL_MAP accepted a non-EU inference profile — EU residency "
            "is asserted in the privacy policy and the DPIA, so the override must "
            "reject or ignore ids outside the EU geography"
        )


class TestCacheTokenCapture:
    """`_cache_tokens` must survive every shape the SDK actually returns.

    The fields are `Optional[int]` on `anthropic.types.Usage` and are absent
    entirely from responses that used no `cache_control` block, so anything
    stricter than defensive reads would start raising in production on the
    first uncached call.
    """

    def test_reads_both_fields_when_present(self) -> None:
        class U:
            cache_creation_input_tokens = 4000
            cache_read_input_tokens = 40000

        assert agents._cache_tokens(U()) == (4000, 40000)

    def test_missing_attributes_mean_zero_not_an_error(self) -> None:
        """An uncached call has no such fields at all."""
        class U:
            input_tokens = 100

        assert agents._cache_tokens(U()) == (0, 0)

    def test_none_is_coerced_to_zero(self) -> None:
        """The SDK types both as Optional[int]; None reaches arithmetic
        otherwise and raises TypeError inside cost_cents."""
        class U:
            cache_creation_input_tokens = None
            cache_read_input_tokens = None

        assert agents._cache_tokens(U()) == (0, 0)

    def test_stream_initialises_cache_counters_outside_the_try(self) -> None:
        """The streaming path records usage in a `finally`, so the counters must
        exist even when the stream raises before the final message arrives.

        Assigning them only inside the try would raise NameError in the finally
        and replace the real exception with a bogus one — the failure would
        surface as an unrelated crash, which is the worst kind to debug.
        """
        import inspect

        src = inspect.getsource(agents.call_stream)
        # Anchor on the stream itself, not on "try:" — an earlier try/except
        # sits inside the prompt_kind branch, so splitting on the first one
        # would pass regardless of where the counters are set.
        init_at = min(src.index("cc_tokens = 0"), src.index("cr_tokens = 0"))
        stream_at = src.index("client.messages.stream")
        assert init_at < stream_at, (
            "cache counters must be initialised before the streaming try block, "
            "or the finally that records usage raises NameError on an early error"
        )
