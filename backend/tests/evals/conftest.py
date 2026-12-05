"""Eval-test conftest:

1. Skip every test in this directory unless a real ANTHROPIC_API_KEY
   is set. The placeholder 'sk-test-placeholder' from the root conftest
   is enough for unit tests with mocked clients, but useless for real
   Haiku calls. We treat any key starting with 'sk-test-' or 'sk-ci-'
   as a placeholder.

2. Autouse fixture monkey-patching `_resolve_system` on the optional-db
   classifiers (safety, topic_classifier) to return the latest audit
   migration's v2 body. Without this fixture, the eval suites would
   exercise only the v1 bootstrap fallback (because they call
   check_distress/classify without a db argument). Production paths
   read v2 from prompt_templates via get_prompt — this fixture lets
   the eval suite reach the same body via the same code path, without
   DB infrastructure. Auto-promotes on future audits (the migration-
   walking helper picks the newest match per kind). See the
   2026-05-20 ADR (commit 7cbc2d5) for the gap rationale and the
   decision to go with the monkey-patch approach over a test-DB seed.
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


# Production moved to Bedrock (docs/07, 2026-08-20). Evals written against the
# direct Anthropic client still need ANTHROPIC_API_KEY; evals marked
# `bedrock_ok` route through `app.agents._get_client()` and run wherever the
# app itself can call a model — a Bedrock-configured environment included.
_HAS_BEDROCK = os.environ.get("LLM_PROVIDER", "").strip().lower() == "bedrock" and bool(
    os.environ.get("AWS_ACCESS_KEY_ID") or os.environ.get("AWS_PROFILE")
)


# OpenRouter-routed evals (test_model_lab_cases.py) need only an OpenRouter
# key; they never touch the Anthropic or Bedrock clients.
_HAS_OPENROUTER = bool(os.environ.get("OPENROUTER_API_KEY", "").strip())


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    skip_openrouter = pytest.mark.skip(reason="no OPENROUTER_API_KEY set")
    for item in items:
        if "openrouter_ok" in item.keywords and not _HAS_OPENROUTER:
            item.add_marker(skip_openrouter)
    if _HAS_REAL_KEY:
        return
    skip_direct = pytest.mark.skip(reason="no real ANTHROPIC_API_KEY set (placeholder detected)")
    skip_all = pytest.mark.skip(
        reason="no real ANTHROPIC_API_KEY and LLM_PROVIDER is not bedrock with AWS credentials"
    )
    for item in items:
        if "eval" not in item.keywords or "openrouter_ok" in item.keywords:
            continue
        if _HAS_BEDROCK and "bedrock_ok" in item.keywords:
            continue
        item.add_marker(skip_direct if _HAS_BEDROCK else skip_all)


# ── Latest-audit-body resolver + autouse fixture ───────────────────────────

# Re-exported so existing `from tests.evals.conftest import latest_db_body`
# imports keep working. The resolver lives in prompt_bodies.py (ast-based;
# the old regex scanner here mis-read 14 of 21 kinds, see that module).
from tests.evals.prompt_bodies import latest_db_body  # noqa: E402,F401


@pytest.fixture(autouse=True)
def use_latest_audited_prompts(monkeypatch):
    """Autouse: monkey-patch `_resolve_system` on both optional-db
    classifiers to return the latest audit migration's v2 body.

    Scoped to tests/evals/ via co-location of this conftest. Runs for
    every test in this directory, exercising the v2 production prompts
    via real Haiku calls without DB infrastructure.
    """
    from app.agents import safety, topic_classifier
    safety_body = latest_db_body("safety_distress")
    topic_body = latest_db_body("topic_classifier")
    monkeypatch.setattr(safety, "_resolve_system", lambda db: safety_body)
    monkeypatch.setattr(topic_classifier, "_resolve_system", lambda db: topic_body)
