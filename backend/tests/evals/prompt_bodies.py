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

import ast
import functools
import re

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


_SEED_BODY_RE = re.compile(r"^_[A-Z0-9_]+_V\d+$")


def _seed_body(source: str) -> object:
    """Body of a seed migration (one that creates a new prompt kind with
    `_KIND_NEW` and a `_<NAME>_V<n>` string, e.g. 0273, 0286): the single
    module-level constant so named. NotImplemented when there is not exactly
    one, or it is not a plain string literal."""
    names = [
        t.id
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign)
        for t in node.targets
        if isinstance(t, ast.Name) and _SEED_BODY_RE.match(t.id)
    ]
    if len(names) != 1:
        return NotImplemented
    body = module_constants(source, (names[0],)).get(names[0])
    return body if isinstance(body, str) else NotImplemented


@functools.cache
def _seed_bodies() -> dict[str, tuple[str, object]]:
    """kind -> (migration, body) for every seed migration. Seed migrations
    create a kind, so any audit migration for it is newer."""
    out: dict[str, tuple[str, object]] = {}
    for path in _migrations_oldest_first(ALEMBIC_DIR):
        source = path.read_text(encoding="utf-8")
        if "_KIND_NEW" not in source:
            continue
        kind = module_constants(source, ("_KIND_NEW",)).get("_KIND_NEW")
        if isinstance(kind, str):
            out[kind] = (path.name, _seed_body(source))
    return out


def latest_db_body(kind: str) -> str:
    """`_NEW_CONTENT` of the newest audit migration whose `_KIND == kind`;
    for a kind no audit migration has touched yet, its seed migration's body."""
    baseline = baselines().get(kind)
    if baseline is None:
        seed = _seed_bodies().get(kind)
        if seed is None:
            raise PromptBodyError(f"no audit or seed migration found for kind={kind!r}")
        if not isinstance(seed[1], str):
            raise PromptBodyError(
                f"{seed[0]} seeds kind={kind!r} but has no single plain _<NAME>_V<n> body"
            )
        return seed[1]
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
    seed = _seed_bodies().get(kind)
    for path in _migrations_oldest_first(ALEMBIC_DIR):
        if path.name == migration:
            break
        if seed is not None and path.name == seed[0]:
            found_any = True
            previous = seed[1] if isinstance(seed[1], str) else None
            continue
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
