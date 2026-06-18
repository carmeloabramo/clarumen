"""Guards for render_cover_letter_pdf's template_key contract.

The cover letter inherits the job's `cv_template_used` (cover-letter revamp,
2026-06-12). The column is nullable and written from request bodies, so the
renderer must reject unknown keys loudly (mirroring render_cv) rather than
silently reading a nonexistent CSS file. Validation runs before the lazy
WeasyPrint import, so these tests need no native dependencies.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from uuid import uuid4

import pytest

from app.services.pdf import PDFError, render_cover_letter_pdf

_VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _load_migration(stem: str):
    """Import a migration module by file stem (the leading digits make the
    filename an invalid module identifier, so a normal import won't do).

    The migration does `from alembic import op` at module scope but never
    calls op until upgrade()/downgrade() run under a live migration context;
    here we only read its string constants. The local `backend/alembic/`
    script dir also shadows the installed alembic package as a namespace
    package, so we stub `alembic.op` for the duration of the exec and
    restore the original binding afterwards."""
    path = _VERSIONS / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(stem, path)
    mod = importlib.util.module_from_spec(spec)
    saved = sys.modules.get("alembic")
    stub = types.ModuleType("alembic")
    stub.op = types.SimpleNamespace()
    sys.modules["alembic"] = stub
    try:
        spec.loader.exec_module(mod)
    finally:
        if saved is not None:
            sys.modules["alembic"] = saved
        else:
            del sys.modules["alembic"]
    return mod


def test_unknown_template_key_raises() -> None:
    with pytest.raises(PDFError, match="Unknown template"):
        render_cover_letter_pdf(
            account_id=uuid4(), job_id=uuid4(), markdown="Hello",
            template_key="not_a_template",
        )


def test_v3_migration_derives_cleanly_from_v2() -> None:
    """0177's content-based guard (_PRIOR_CONTENT) must byte-match what 0073
    actually wrote (its _NEW_CONTENT), or upgrade() would abort on a live DB.
    test_chain_drift.py enforces that boundary statically; this test adds the
    semantic check that v3's intended edits (readability block, optional fifth
    paragraph, 300-word cap, interests) are present and the v2 phrasings gone."""
    v2 = _load_migration("0073_cover_letter_v2_audit")
    v3 = _load_migration("0177_cover_letter_v3_readability_interests")

    # Guard string matches the live v2 body exactly.
    assert v3._PRIOR_CONTENT == v2._NEW_CONTENT
    # v3 genuinely differs from v2.
    assert v3._NEW_CONTENT != v3._PRIOR_CONTENT

    # New readability/interests markers present.
    assert "# Readability — no wall of text" in v3._NEW_CONTENT
    assert "four short paragraphs" in v3._NEW_CONTENT
    assert "Interests & Activities" in v3._NEW_CONTENT
    assert "Hard cap: 300 words across the whole letter." in v3._NEW_CONTENT
    assert "Fit (3-4 sentences)" in v3._NEW_CONTENT

    # Old phrasing gone.
    assert "exactly four paragraphs" not in v3._NEW_CONTENT
    assert "350 words across all four paragraphs" not in v3._NEW_CONTENT
    assert "Fit (3-5 sentences)" not in v3._NEW_CONTENT

    # Untouched guardrails preserved verbatim.
    assert "the central rule of this prompt" in v3._NEW_CONTENT
    assert "# Regulated and screened domains" in v3._NEW_CONTENT
    assert "# Strategy context opacity" in v3._NEW_CONTENT
    assert "If the honest letter is 220 words, ship 220 words" in v3._NEW_CONTENT
