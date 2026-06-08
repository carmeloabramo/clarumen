"""One-shot generator: emits Alembic migration 0157 (tailoring v16 -> v17),
which makes the per-role context summary MANDATORY on every primary and
mid-tier role (any role carrying full bullets) and forbids dropping it as a
length lever. Only the marginal 1-2-bullet tier may omit it, and a role with
no career-base context material has none to write (anti-fabrication carve-out).

Mirrors `_gen_interests_default.py` (which produced 0155/0156). Kept in-repo
per the builder-extraction convention (see `docs/13-decisions.md`
2026-05-20): the prior body is pulled from the previous migration's
`_NEW_CONTENT`, so the byte-identity SHAs can never drift. Re-running
reconstructs an identical migration body byte-for-byte. Do NOT delete.

Usage:
    cd backend && uv run python scripts/_gen_role_summary_protect.py
"""
from __future__ import annotations

import hashlib
import importlib.util
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
VERSIONS = HERE.parent / "alembic" / "versions"


def _load_content(filename: str, attr: str) -> str:
    """Import a migration module by file path and pull a string attribute."""
    path = VERSIONS / filename
    spec = importlib.util.spec_from_file_location(filename.replace(".py", ""), path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, attr)


def _splice(prior: str, find: str, replace: str) -> str:
    if find not in prior:
        raise SystemExit(f"splice target not found:\n---\n{find}\n---")
    if prior.count(find) > 1:
        raise SystemExit("splice target is not unique; tighten the anchor")
    return prior.replace(find, replace)


_TEMPLATE = '''\
"""{title}

Revision ID: {revision}
Revises: {down_revision}
Create Date: 2026-06-08

Surgical splice on the prior body. Content-guard on both upgrade and downgrade.

  _PRIOR_CONTENT sha256 = {prior_sha}
  _NEW_CONTENT   sha256 = {new_sha}

Forward-only; downgrade restores the prior body.
"""
import hashlib
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = {revision_lit}
down_revision: str | None = {down_revision_lit}
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KIND = {kind_lit}

_PRIOR_SHA256 = {prior_sha_lit}
_NEW_SHA256   = {new_sha_lit}

_PRIOR_CONTENT = {prior_lit}

_NEW_CONTENT = {new_lit}


def upgrade() -> None:
    actual_prior = hashlib.sha256(_PRIOR_CONTENT.encode("utf-8")).hexdigest()
    actual_new = hashlib.sha256(_NEW_CONTENT.encode("utf-8")).hexdigest()
    if actual_prior != _PRIOR_SHA256:
        raise RuntimeError(f"{{_KIND}}: _PRIOR_CONTENT sha mismatch (got {{actual_prior}}).")
    if actual_new != _NEW_SHA256:
        raise RuntimeError(f"{{_KIND}}: _NEW_CONTENT sha mismatch (got {{actual_new}}).")
    bind = op.get_bind()
    row = bind.execute(
        sa.text("SELECT id, content, version FROM prompt_templates WHERE kind = :k"),
        {{"k": _KIND}},
    ).first()
    if row is None:
        return
    template_id, old_content, old_version = row
    if old_content == _NEW_CONTENT:
        return
    if old_content != _PRIOR_CONTENT:
        raise RuntimeError(f"{{_KIND}}: live content != expected prior body. Resolve manually.")
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {{"tid": template_id, "k": _KIND, "v": old_version, "c": old_content}},
    )
    new_version = old_version + 1
    bind.execute(
        sa.text(
            "INSERT INTO prompt_template_versions (id, template_id, kind, version, content) "
            "VALUES (gen_random_uuid(), :tid, :k, :v, :c) "
            "ON CONFLICT ON CONSTRAINT uq_prompt_version DO NOTHING"
        ),
        {{"tid": template_id, "k": _KIND, "v": new_version, "c": _NEW_CONTENT}},
    )
    bind.execute(
        sa.text("UPDATE prompt_templates SET content = :c, version = :v WHERE id = :tid"),
        {{"c": _NEW_CONTENT, "v": new_version, "tid": template_id}},
    )


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(
        sa.text("SELECT id, content, version FROM prompt_templates WHERE kind = :k"),
        {{"k": _KIND}},
    ).first()
    if row is None:
        return
    template_id, current_content, current_version = row
    if current_content != _NEW_CONTENT:
        raise RuntimeError(f"{{_KIND}}: live content != _NEW_CONTENT; cannot downgrade.")
    prior_version = bind.execute(
        sa.text(
            "SELECT version FROM prompt_template_versions "
            "WHERE template_id = :tid AND content = :c ORDER BY version DESC LIMIT 1"
        ),
        {{"tid": template_id, "c": _PRIOR_CONTENT}},
    ).scalar()
    if prior_version is None:
        raise RuntimeError(f"{{_KIND}}: prior content missing; cannot restore.")
    bind.execute(
        sa.text("UPDATE prompt_templates SET content = :c, version = :v WHERE id = :tid"),
        {{"c": _PRIOR_CONTENT, "v": prior_version, "tid": template_id}},
    )
    bind.execute(
        sa.text("DELETE FROM prompt_template_versions WHERE template_id = :tid AND version = :v"),
        {{"tid": template_id, "v": current_version}},
    )
'''


def _migration_body(
    *, revision: str, down_revision: str, kind: str,
    prior_content: str, new_content: str, title: str,
) -> str:
    prior_sha = hashlib.sha256(prior_content.encode("utf-8")).hexdigest()
    new_sha = hashlib.sha256(new_content.encode("utf-8")).hexdigest()
    return _TEMPLATE.format(
        title=title,
        revision=revision,
        down_revision=down_revision,
        prior_sha=prior_sha,
        new_sha=new_sha,
        revision_lit=repr(revision),
        down_revision_lit=repr(down_revision),
        kind_lit=repr(kind),
        prior_sha_lit=repr(prior_sha),
        new_sha_lit=repr(new_sha),
        prior_lit=repr(prior_content),
        new_lit=repr(new_content),
    )


# ── tailoring v16 → v17 ──────────────────────────────────────────────────────
tl_v16 = _load_content("0155_tailoring_v16_interests_default.py", "_NEW_CONTENT")

tl_find = (
    "Roles in the 1-2-bullet tier may omit the summary when space is tight. "
    "The `Other experiences` paragraph never carries summaries, bullets, or "
    "dates. Summaries cost ~1 rendered line each — pay for them by trimming the "
    "lowest-relevance bullet, never by dropping the summary on the roles most "
    "relevant to this JD."
)
tl_replace = (
    "The role-context summary is MANDATORY on every primary and mid-tier role — "
    "any role carrying full achievement bullets gets one, and it is NOT a length "
    "lever: never drop a summary to save space; trim the lowest-relevance bullet "
    "instead. The ONLY roles that may omit it are those in the marginal "
    "1-2-bullet tier, and only when space is genuinely tight. The `Other "
    "experiences` paragraph never carries summaries, bullets, or dates. One "
    "non-space exception: a role whose career-base record provides no team, "
    "mandate, or scope material has no summary to write — leave it out rather "
    "than invent scale (the anti-fabrication rule governs)."
)
tl_v17 = _splice(tl_v16, tl_find, tl_replace)


def _write(path: pathlib.Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")
    print(f"wrote {path.relative_to(HERE.parent)}  ({len(content)} bytes)")


_write(
    VERSIONS / "0157_tailoring_v17_role_summary_protect.py",
    _migration_body(
        revision="0157",
        down_revision="0156",
        kind="tailoring",
        prior_content=tl_v16,
        new_content=tl_v17,
        title="tailoring v17 — role-context summary mandatory on primary + mid-tier",
    ),
)
