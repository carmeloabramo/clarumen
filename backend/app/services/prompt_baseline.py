"""What each prompt kind's body SHOULD be, according to the migration files.

Every prompt bump since 0068 is an audit migration assigning module-level
`_KIND = "<kind>"` and `_NEW_CONTENT = <string literal>`. The newest such
migration for a kind holds the body `alembic upgrade head` leaves in
`prompt_templates`. Two consumers:

- `tests/evals/prompt_bodies.py` — evals load the production body without
  a database.
- `GET /admin/prompts/drift` — shows which live prompts no longer match
  their migration baseline. That matters because every audit migration
  refuses to run when the live body differs from its expected prior body
  (most often an edit made in /admin/prompts), and with auto-deploy from
  `main` a refused migration blocks the deploy. Check drift before merging
  a prompt PR.

Parsed with `ast.literal_eval`, never a regex: it reads any Python string
literal (either quote style, implicit concatenation, escapes, non-ASCII)
exactly as Python does. A regex scanner that only understood double quotes
mis-read 14 of 21 kinds until 2026-12.
"""
from __future__ import annotations

import ast
import functools
import pathlib
import re
from dataclasses import dataclass

ALEMBIC_DIR = pathlib.Path(__file__).resolve().parents[2] / "alembic" / "versions"

# Any-width numeric prefix, sorted numerically (a fixed-width glob expires).
_REVISION_RE = re.compile(r"^(\d+)_.*\.py$")


@dataclass(frozen=True)
class Baseline:
    migration: str
    # None when the newest migration for the kind assigns _NEW_CONTENT as
    # something other than a plain literal (computed): there is a baseline
    # migration but no body we can trust. Never silently use an older one.
    body: str | None


def module_constants(source: str, names: tuple[str, ...]) -> dict[str, object]:
    """Module-level `NAME = <literal>` assignments in `source`, by name.

    A name whose value is not a literal maps to the `NotImplemented`
    sentinel so callers can tell "assigned but computed" from "absent".
    """
    tree = ast.parse(source)
    found: dict[str, object] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name) and target.id in names:
                try:
                    found[target.id] = ast.literal_eval(value)
                except ValueError:
                    found[target.id] = NotImplemented
    return found


def _migrations_oldest_first(directory: pathlib.Path) -> list[pathlib.Path]:
    numbered = []
    for path in directory.glob("*.py"):
        m = _REVISION_RE.match(path.name)
        if m:
            numbered.append((int(m.group(1)), path))
    return [p for _, p in sorted(numbered)]


@functools.cache
def baselines(directory: pathlib.Path = ALEMBIC_DIR) -> dict[str, Baseline]:
    """Newest audit-migration baseline per kind. Migration files don't change
    at runtime, so the scan (a few hundred files) runs once per process."""
    out: dict[str, Baseline] = {}
    for path in _migrations_oldest_first(directory):
        source = path.read_text(encoding="utf-8")
        if "_KIND" not in source:
            continue
        consts = module_constants(source, ("_KIND", "_NEW_CONTENT"))
        kind = consts.get("_KIND")
        if not isinstance(kind, str):
            continue
        body = consts.get("_NEW_CONTENT")
        # Later files overwrite earlier ones: the newest migration wins.
        out[kind] = Baseline(migration=path.name, body=body if isinstance(body, str) else None)
    return out
