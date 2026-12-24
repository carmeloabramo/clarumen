"""Pytest configuration for the backend test suite.

Sets required env vars BEFORE any `app.*` import so `app.config.Settings`
(which has no defaults for db_url / session_secret / data_encryption_key)
doesn't fail to construct. The values are placeholders — tests that need
a real DB or LLM should mock their dependencies, not rely on these being
live.
"""

from __future__ import annotations

import os

os.environ.setdefault("DB_URL", "sqlite:///:memory:")
os.environ.setdefault("SESSION_SECRET", "test-session-secret-do-not-use-in-prod")
os.environ.setdefault("DATA_ENCRYPTION_KEY", "test-data-key-do-not-use-in-prod")
os.environ.setdefault("ANTHROPIC_API_KEY", "sk-test-placeholder")
# Pin provider/storage to the local defaults so a developer's backend/.env
# (which may point at real object storage for manual validation) can't leak into
# the test suite. os.environ takes precedence over the .env file in
# pydantic-settings, and setdefault still lets a deliberate shell override win.
os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("LLM_PROVIDER", "anthropic")

import pytest


@pytest.fixture
def local_storage(tmp_path, monkeypatch):
    """Point object storage at an isolated tmp dir and reset the cached backend.

    The renderers (`services/pdf.py`) and serve endpoints go through
    `storage.get_storage()`, which is lru_cached and reads
    `settings.storage_local_root` once. Tests that render or serve artefacts
    use this fixture to (a) redirect writes into `tmp_path` instead of the
    `/data/pdfs` default and (b) get a handle for asserting the stored bytes.
    Clearing the cache on the way in *and* out keeps the temp backend from
    leaking into other tests.
    """
    from app.config import settings
    from app.services import storage as storage_mod

    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "storage_local_root", str(tmp_path))
    storage_mod.get_storage.cache_clear()
    try:
        yield storage_mod.get_storage()
    finally:
        storage_mod.get_storage.cache_clear()
