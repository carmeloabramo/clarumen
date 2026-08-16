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
