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

from app.services.prompt_baseline import (
    ALEMBIC_DIR,
    _migrations_oldest_first,
    baselines,
    module_constants,
)

__all__ = [
    "ALEMBIC_DIR",
    "PromptBodyError",
    "body_before",
    "latest_db_body",
    "migration_kind",
    "module_constants",
]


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


def migration_kind(migration: str) -> str:
    """`_KIND` of one audit migration file, by file name."""
    path = ALEMBIC_DIR / migration
    if not path.is_file():
        raise PromptBodyError(f"no migration file {migration!r}")
    kind = module_constants(path.read_text(encoding="utf-8"), ("_KIND",)).get("_KIND")
    if not isinstance(kind, str):
        raise PromptBodyError(f"{migration} has no module-level _KIND string")
    return kind


def body_before(kind: str, migration: str) -> str:
    """The body `kind` had just before `migration` ran: `_NEW_CONTENT` of the
    newest audit migration for `kind` older than `migration`. The "before"
    side of an eval-gate run (tests/test_prompt_eval_gate.py)."""
    previous: str | None = None
    found_any = False
    for path in _migrations_oldest_first(ALEMBIC_DIR):
        if path.name == migration:
            break
        source = path.read_text(encoding="utf-8")
        if "_KIND" not in source:
            continue
        consts = module_constants(source, ("_KIND", "_NEW_CONTENT"))
        if consts.get("_KIND") != kind:
            continue
        found_any = True
        body = consts.get("_NEW_CONTENT")
        previous = body if isinstance(body, str) else None
    else:
        raise PromptBodyError(f"migration {migration!r} not found")
    if not found_any:
        raise PromptBodyError(f"no audit migration for kind={kind!r} before {migration}")
    if previous is None:
        raise PromptBodyError(
            f"the audit migration for kind={kind!r} before {migration} has a computed "
            "_NEW_CONTENT; refusing to guess the previous body."
        )
    return previous
