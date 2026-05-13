"""Pytest configuration for the backend test suite.

Sets required env vars BEFORE any `app.*` import so `app.config.Settings`
(which has no defaults for db_url / app_secret) doesn't fail to construct.
The values are placeholders — tests that need a real DB or LLM should mock
their dependencies, not rely on these being live.
"""

from __future__ import annotations

import os

os.environ.setdefault("DB_URL", "sqlite:///:memory:")
os.environ.setdefault("APP_SECRET", "test-secret-do-not-use-in-prod")
os.environ.setdefault("ANTHROPIC_API_KEY", "sk-test-placeholder")
