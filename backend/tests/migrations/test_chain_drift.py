"""Static chain-drift guard for per-prompt audit migrations.

Closes postmortem lesson #5 from `docs/13-decisions.md::2026-05-20
- Postmortem: migration-chain assumption drift`. The 2026-05-20 incident
ran `0063_coach_system_v4_stage_sentinel` as a silent no-op in prod
because `0054_data_envelope_anchor` had bumped the row's version field
as a side effect, and `0063`'s `if row.version >= new_version: return`
guard short-circuited. The next per-prompt audit (`0082`) then refused
to write because its `_PRIOR_CONTENT` assumed `0063` had actually run.

This test catches the same class of bug at PR-review time by walking
the per-kind chain of audit migrations and asserting byte-identity
between each migration's declared `_NEW_CONTENT` and the next
migration-on-that-kind's `_PRIOR_CONTENT`. Any silent no-op breaks
this invariant the moment a subsequent audit lands, because the next
audit's "what I expect to overwrite" no longer matches reality.

The convention enforced (templated by migration `0068` and forward):
each audit migration that touches `prompt_templates` declares the
top-level constants `_KIND`, `_PRIOR_CONTENT`, `_NEW_CONTENT`. Newer
audits (`0075`+) additionally declare `_PRIOR_SHA256` / `_NEW_SHA256`
which the migration itself asserts byte-identity against at runtime;
when present, this test also verifies those declared sha256 hashes
agree with the actual sha256 of the declared content strings.

Why static analysis and not a Postgres runtime test: the runtime
variant requires a Postgres CI fixture which we don't have today.
Static analysis catches the same byte-identity drift without DB
infrastructure. The runtime variant remains queued for the next
side-effect-only migration class (the `0054` shape, which touches
rows without going through the `_PRIOR_CONTENT` / `_NEW_CONTENT`
convention).
"""
from __future__ import annotations

import ast
import hashlib
import re
from pathlib import Path

import pytest

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "alembic" / "versions"

# Names this parser extracts from each migration. All audit migrations
# from 0068 onward declare _KIND + _PRIOR_CONTENT + _NEW_CONTENT.
# Newer audits (0075+) additionally declare _PRIOR_SHA256 + _NEW_SHA256.
_REQUIRED_NAMES = ("_KIND", "_PRIOR_CONTENT", "_NEW_CONTENT")
_OPTIONAL_NAMES = ("_PRIOR_SHA256", "_NEW_SHA256")

_REVISION_PREFIX_RE = re.compile(r"^(\d{4})_")

# Tuple shape returned by _audit_migrations(): (revision int, path, constants).
AuditMigration = tuple[int, Path, dict[str, str]]


def _extract_constants(path: Path) -> dict[str, str] | None:
    """Parse `path` as Python and return a dict of top-level string
    assignments whose targets match `_REQUIRED_NAMES + _OPTIONAL_NAMES`.

    Returns None if `_KIND` is not present (the file is not an audit
    migration under this convention). Returns a partial dict if some
    required constants are missing — the caller decides whether to
    treat that as an error.
    """
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))

    targets = set(_REQUIRED_NAMES + _OPTIONAL_NAMES)
    out: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name) or target.id not in targets:
            continue
        # ast.Constant covers both regular and triple-quoted string
        # literals. Migrations use literal strings only for these
        # constants (no concatenations, no f-strings), per the
        # convention templated by 0068+.
        if isinstance(node.value, ast.Constant) and isinstance(
            node.value.value, str
        ):
            out[target.id] = node.value.value

    if "_KIND" not in out:
        return None
    return out


def _revision_int(path: Path) -> int:
    match = _REVISION_PREFIX_RE.match(path.name)
    if match is None:
        raise ValueError(f"migration filename has no 4-digit revision prefix: {path.name}")
    return int(match.group(1))


def _audit_migrations() -> list[AuditMigration]:
    """Discover audit migrations following the _KIND convention.

    Returned tuples are sorted by revision number ascending.
    """
    results: list[AuditMigration] = []
    for path in MIGRATIONS_DIR.glob("*.py"):
        constants = _extract_constants(path)
        if constants is None:
            continue
        results.append((_revision_int(path), path, constants))
    results.sort(key=lambda item: item[0])
    return results


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture(scope="module")
def audit_migrations() -> list[AuditMigration]:
    migrations = _audit_migrations()
    assert migrations, (
        "no audit migrations discovered under "
        f"{MIGRATIONS_DIR} — the _KIND convention should yield at "
        "least the 0068+ run. Has the directory layout changed?"
    )
    return migrations


def test_required_constants_present(audit_migrations: list[AuditMigration]) -> None:
    """Every migration declaring `_KIND` must also declare
    `_PRIOR_CONTENT` and `_NEW_CONTENT` per the 0068+ convention."""
    failures: list[str] = []
    for _revision, path, constants in audit_migrations:
        missing = [name for name in _REQUIRED_NAMES if name not in constants]
        if missing:
            failures.append(f"{path.name}: missing {missing}")
    assert not failures, (
        "audit migrations missing required constants — the convention "
        "templated by 0068 requires _KIND + _PRIOR_CONTENT + "
        "_NEW_CONTENT to be declared at module scope so this static "
        "guard can verify chain consistency:\n  " + "\n  ".join(failures)
    )


def test_declared_sha256_matches_content(audit_migrations: list[AuditMigration]) -> None:
    """For migrations that declare `_PRIOR_SHA256` / `_NEW_SHA256`
    (the 0075+ pattern), the declared hashes must agree with the
    actual sha256 of the declared content. The migration's runtime
    `_validate_sha256()` helper asserts the same invariant at deploy
    time; this test catches the divergence at PR-review time so a
    bad merge can't slip through into a deploy crash."""
    failures: list[str] = []
    for _revision, path, constants in audit_migrations:
        for content_key, sha_key in (
            ("_PRIOR_CONTENT", "_PRIOR_SHA256"),
            ("_NEW_CONTENT", "_NEW_SHA256"),
        ):
            if sha_key not in constants:
                continue
            actual = _sha256(constants[content_key])
            declared = constants[sha_key]
            if actual != declared:
                failures.append(
                    f"{path.name}: {sha_key} declared {declared} "
                    f"but sha256({content_key}) is {actual}"
                )
    assert not failures, (
        "declared sha256 hashes diverge from their content strings — "
        "either the content was edited without updating the hash, or "
        "the hash was edited without updating the content:\n  "
        + "\n  ".join(failures)
    )


def test_chain_byte_identity_per_kind(audit_migrations: list[AuditMigration]) -> None:
    """For each prompt kind, every consecutive pair of audit
    migrations (ordered by revision number) must agree at the
    boundary: the later migration's `_PRIOR_CONTENT` must byte-equal
    the earlier migration's `_NEW_CONTENT`.

    This is the core invariant. The 2026-05-20 silent no-op would
    have surfaced here the moment a follow-up audit on `coach_system`
    landed claiming `_PRIOR_CONTENT == _COACH_SYSTEM_V4`, because the
    earlier writer's `_NEW_CONTENT` was actually v3+anchor in prod.
    Any future side-effect migration that modifies a prompt row
    without going through this convention will manifest here when
    the next per-kind audit ships."""
    by_kind: dict[str, list[AuditMigration]] = {}
    for entry in audit_migrations:
        kind = entry[2]["_KIND"]
        by_kind.setdefault(kind, []).append(entry)

    failures: list[str] = []
    for kind, entries in by_kind.items():
        # entries is already in revision-ascending order because the
        # source list is sorted that way.
        # zip(strict=False) is intentional: entries[1:] is one shorter
        # than entries by construction — we want exactly that pairing.
        for earlier, later in zip(entries, entries[1:], strict=False):
            earlier_new = earlier[2]["_NEW_CONTENT"]
            later_prior = later[2]["_PRIOR_CONTENT"]
            if earlier_new == later_prior:
                continue
            failures.append(
                f"kind={kind!r}: {later[1].name}._PRIOR_CONTENT does "
                f"not byte-equal {earlier[1].name}._NEW_CONTENT "
                f"(sha {_sha256(later_prior)} vs {_sha256(earlier_new)}). "
                "This means either a non-audit migration silently "
                "modified the row between these two audits, or one of "
                "the audits was authored against the wrong baseline. "
                "See docs/13-decisions.md::2026-05-20 - Postmortem: "
                "migration-chain assumption drift."
            )

    assert not failures, "chain-drift detected:\n  " + "\n  ".join(failures)
