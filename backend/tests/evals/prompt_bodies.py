"""Resolve the prompt body production runs, from the migration files alone.

Thin wrapper over `app.services.prompt_baseline` (shared with the
/admin/prompts drift check). Raises instead of falling back: an eval must
never run against an older or partial body. The previous regex scanner
here only understood double-quoted literals and mis-read 14 of 21 kinds
(topic_classifier resolved to the 17-char "[...truncated...]"), so the
evals tested a different prompt than production.

`tests/integration/test_eval_prompt_bodies_pg.py` checks every body this
resolves against a real migrated database in the CI `backend-pg` job.
"""
from __future__ import annotations

from app.services.prompt_baseline import baselines, module_constants

__all__ = ["PromptBodyError", "latest_db_body", "module_constants"]


class PromptBodyError(RuntimeError):
    """The latest migration for a kind cannot be resolved to a body."""


def latest_db_body(kind: str) -> str:
    """`_NEW_CONTENT` of the newest audit migration whose `_KIND == kind`."""
    baseline = baselines().get(kind)
    if baseline is None:
        raise PromptBodyError(f"no audit migration found for kind={kind!r}")
    if baseline.body is None:
        raise PromptBodyError(
            f"{baseline.migration} is the latest migration for kind={kind!r} but its "
            "_NEW_CONTENT is not a plain string literal; refusing to fall back to an "
            "older body."
        )
    return baseline.body
