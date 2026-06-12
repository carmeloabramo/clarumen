"""One-shot generator: emits Alembic migration 0167 (tailoring v17 -> v18),
which adds a `# Bullet emphasis` section: every Experience bullet bolds
exactly ONE span — the quantified result when the bullet has one, otherwise
the single most JD-relevant phrase — so the recruiter's 6-second scan lands
on the meat. Tight spans (2-6 words), bullets only, never a licence to
upgrade a claim.

Mirrors `_gen_role_summary_protect.py` (which produced 0157). Kept in-repo
per the builder-extraction convention (see `docs/13-decisions.md`
2026-05-20): the prior body is pulled from the previous migration's
`_NEW_CONTENT`, so the byte-identity SHAs can never drift. Re-running
reconstructs an identical migration body byte-for-byte. Do NOT delete.

Usage:
    cd backend && uv run python scripts/_gen_tailoring_v18.py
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
Create Date: 2026-06-12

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


# ── tailoring v17 → v18 ──────────────────────────────────────────────────────
tl_v17 = _load_content("0157_tailoring_v17_role_summary_protect.py", "_NEW_CONTENT")

# Guard against the prior body drifting (a later migration bumping `tailoring`
# without this generator being updated to chain from it).
_EXPECTED_V17_SHA = "8682302919e980b77784d84cfa4b54eed766d8010f911fef0b55d4195913e434"
_actual = hashlib.sha256(tl_v17.encode("utf-8")).hexdigest()
if _actual != _EXPECTED_V17_SHA:
    raise SystemExit(
        f"v17 body sha mismatch (got {_actual}) — chain from the latest tailoring migration"
    )

tl_find = "# Role detail tiering\n- Default boundary:"
tl_replace = (
    "# Bullet emphasis (recruiter-scan bolding)\n"
    "- In every Experience bullet, bold exactly ONE span with `**…**`: the "
    "quantified result when the bullet carries one (the number plus its "
    'immediate object — "**40% in two quarters**", "**from 4 to 12 '
    'engineers**"), otherwise the single most JD-relevant phrase in the '
    "bullet.\n"
    "- Keep the span tight: 2-6 words. Never bold a whole bullet, the opening "
    'verb alone, or filler ("successfully", "various teams"). One span per '
    "bullet — when everything is bold, nothing is.\n"
    "- Bold lives in Experience bullets ONLY. Role-context summaries, the "
    "Summary prose, the Skills strip, Education, and Certifications stay "
    "unbolded. (The existing bold rules stand: the tagline line, and the "
    "company names/domains in `Other experiences`.)\n"
    "- Bolding is emphasis, not licence: the bolded span must already satisfy "
    "every anti-fabrication and re-phrase rule above. Emphasis never upgrades "
    "a claim.\n"
    "\n"
    "# Role detail tiering\n- Default boundary:"
)
tl_v18 = _splice(tl_v17, tl_find, tl_replace)


def _write(path: pathlib.Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")
    print(f"wrote {path.relative_to(HERE.parent)}  ({len(content)} bytes)")


_write(
    VERSIONS / "0167_tailoring_v18_bullet_emphasis.py",
    _migration_body(
        revision="0167",
        down_revision="0166",
        kind="tailoring",
        prior_content=tl_v17,
        new_content=tl_v18,
        title="tailoring v18 — one bold emphasis span per Experience bullet",
    ),
)
