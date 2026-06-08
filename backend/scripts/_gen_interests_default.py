"""One-shot generator: emits Alembic migrations 0155 (tailoring v15→v16) and
0156 (cv_composer v9→v10) that flip Interests from an opt-in / first-to-cut
section to a DEFAULT-ON section that renders whenever the candidate has
provided any, cut only as a last resort under page pressure.

Mirrors `_gen_interests_render.py` (which produced 0132/0133). Kept in-repo
per the builder-extraction convention (see `docs/13-decisions.md`
2026-05-20): the prior body is pulled from the previous migration's
`_NEW_CONTENT`, so the byte-identity SHAs can never drift. Re-running
reconstructs identical migration bodies byte-for-byte. Do NOT delete.

Usage:
    cd backend && uv run python scripts/_gen_interests_default.py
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


# ── tailoring v15 → v16 ──────────────────────────────────────────────────────
tl_v15 = _load_content("0154_tailoring_v15_other_experiences.py", "_NEW_CONTENT")

tl_find = (
    "Add `Projects`, `Languages`, `Volunteering`, or `Interests` only if "
    "material. `Volunteering` and `Interests` are optional: compress before "
    "dropping, and omit them if space is tight or they do not serve this job."
)
tl_replace = (
    "Add `Projects`, `Languages`, or `Volunteering` only if material. "
    "`Interests` is a DEFAULT-ON section: whenever the candidate has provided "
    "any, render it — a short, genuine interests line adds a human, culture-fit "
    "touch a recruiter remembers. Keep it; it is the LAST thing to cut, dropped "
    "only if the page budget cannot be met after every other lever (bullets, "
    "certifications, role tiering) has been spent. `Volunteering` stays "
    "optional: compress before dropping, and omit it if space is tight or it "
    "does not serve this job."
)
tl_v16 = _splice(tl_v15, tl_find, tl_replace)

# ── cv_composer v9 → v10 ─────────────────────────────────────────────────────
cv_v9 = _load_content("0132_cv_composer_v9_interests_render.py", "_NEW_CONTENT")

cv_find = (
    "Either way, include only when it adds genuine signal — the candidate's "
    "positioning flags it as career-relevant, or the job signals "
    "culture/personality fit — and default to omit."
)
cv_replace = (
    "Either way, render it by default whenever the candidate has provided any "
    "interests — a short, genuine interests line adds a human touch to the "
    "master CV and gives downstream tailoring real material to surface. It is "
    "the last section to cut if space is genuinely tight; do not drop it merely "
    "because it is optional."
)
cv_v10 = _splice(cv_v9, cv_find, cv_replace)


def _write(path: pathlib.Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")
    print(f"wrote {path.relative_to(HERE.parent)}  ({len(content)} bytes)")


_write(
    VERSIONS / "0155_tailoring_v16_interests_default.py",
    _migration_body(
        revision="0155",
        down_revision="0154",
        kind="tailoring",
        prior_content=tl_v15,
        new_content=tl_v16,
        title="tailoring v16 — interests default-on, cut last",
    ),
)
_write(
    VERSIONS / "0156_cv_composer_v10_interests_default.py",
    _migration_body(
        revision="0156",
        down_revision="0155",
        kind="cv_composer",
        prior_content=cv_v9,
        new_content=cv_v10,
        title="cv_composer v10 — interests default-on, cut last",
    ),
)
