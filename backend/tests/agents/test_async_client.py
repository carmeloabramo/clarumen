"""Unit tests for the AsyncAnthropic singleton (improvement report P1-11).

Two failure modes pinned:
1. Same key → same client (the connection pool actually gets reused).
2. Rotated ANTHROPIC_API_KEY → fresh client on the next call. Pre-fix,
   the singleton captured the key once and the streaming path 401ed
   until a process restart (the sync call() path builds per-call and
   was immune).

No network: AsyncAnthropic construction is local.
"""
from __future__ import annotations

import pytest

import app.agents as agents


@pytest.fixture(autouse=True)
def _reset_singleton():
    """Isolate each test from module-global client state."""
    agents._async_client = None
    agents._async_client_key = None
    yield
    agents._async_client = None
    agents._async_client_key = None


def test_same_key_reuses_client(monkeypatch) -> None:
    monkeypatch.setattr(agents, "_api_key", lambda: "sk-test-key-a")
    first = agents._get_async_client()
    second = agents._get_async_client()
    assert first is second


def test_rotated_key_rebuilds_client(monkeypatch) -> None:
    monkeypatch.setattr(agents, "_api_key", lambda: "sk-test-key-a")
    first = agents._get_async_client()

    monkeypatch.setattr(agents, "_api_key", lambda: "sk-test-key-b")
    second = agents._get_async_client()

    assert first is not second, "rotated key must not keep serving the stale client"
    assert agents._async_client_key == "sk-test-key-b"
