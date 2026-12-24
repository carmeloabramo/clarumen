"""Unit tests for the provider abstraction (direct Anthropic API <-> OpenRouter).

No network: client construction is local, and resolve_model / llm_configured are
pure. OpenRouter-specific transport behaviour lives in test_openrouter_transport.py.
"""

from __future__ import annotations

from anthropic import Anthropic, AsyncAnthropic

from app import agents


def test_resolve_model_is_noop_on_direct_api(monkeypatch):
    monkeypatch.setattr(agents.settings, "llm_provider", "anthropic")
    assert agents.resolve_model("claude-opus-4-8") == "claude-opus-4-8"
    assert agents.resolve_model("claude-sonnet-5-5") == "claude-sonnet-5-5"


def test_llm_configured_direct_needs_key(monkeypatch):
    monkeypatch.setattr(agents.settings, "llm_provider", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-x")
    assert agents.llm_configured() is True
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert agents.llm_configured() is False


def test_llm_configured_openrouter_needs_its_own_key(monkeypatch):
    monkeypatch.setattr(agents.settings, "llm_provider", "openrouter")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-x")  # not the key OpenRouter uses
    monkeypatch.setattr(agents.settings, "openrouter_llm_api_key", "")
    assert agents.llm_configured() is False
    monkeypatch.setattr(agents.settings, "openrouter_llm_api_key", "sk-or-test")
    assert agents.llm_configured() is True


def test_make_clients_on_direct_api(monkeypatch):
    monkeypatch.setattr(agents.settings, "llm_provider", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert isinstance(agents.make_sync_client(), Anthropic)
    assert isinstance(agents.make_async_client(), AsyncAnthropic)
