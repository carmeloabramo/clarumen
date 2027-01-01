"""Settings -> Connected apps shows the connector address of this install."""

from __future__ import annotations

from app.api import connected_apps
from app.config import settings


def test_endpoint_uses_the_configured_public_address(monkeypatch) -> None:
    monkeypatch.setattr(settings, "api_base_url", "https://mcp.example.com/")
    assert connected_apps._mcp_endpoint() == "https://mcp.example.com/mcp"


def test_endpoint_is_left_to_the_browser_when_unset(monkeypatch) -> None:
    monkeypatch.setattr(settings, "api_base_url", "")
    assert connected_apps._mcp_endpoint() is None
