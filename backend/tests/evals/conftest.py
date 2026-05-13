"""Skip every test in this directory unless a real ANTHROPIC_API_KEY is set.

The placeholder 'sk-test-placeholder' from the root conftest is enough for unit
tests with mocked clients, but useless for real Haiku calls. We treat any key
starting with 'sk-test-' or 'sk-ci-' as a placeholder.
"""

from __future__ import annotations

import os

import pytest

# NOTE: evaluated at module-import time. If a future CI pipeline injects the
# real key after the test process has started, this check would already have
# returned False. Not an issue today (CI loads env before pytest); flagged so
# the next reader doesn't wonder why mid-session env changes have no effect.
_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
_HAS_REAL_KEY = bool(_API_KEY) and not (
    _API_KEY.startswith("sk-test-") or _API_KEY.startswith("sk-ci-")
)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if _HAS_REAL_KEY:
        return
    skip = pytest.mark.skip(reason="no real ANTHROPIC_API_KEY set (placeholder detected)")
    for item in items:
        if "eval" in item.keywords:
            item.add_marker(skip)
