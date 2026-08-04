"""Guards on the Art. 50(2) machine-readable AI-generation marking.

Every exported artifact (CV PDF, cover-letter PDF, Career Brief PDF, DOCX)
must carry the marking in document metadata: WeasyPrint maps the
``<meta name="generator">`` element into the PDF info dictionary's Creator
field, and pandoc maps the ``subject`` metadata into DOCX core properties.

Import-safe in the default SQLite job: ``app.services.pdf`` lazy-imports
WeasyPrint/pypandoc inside the render functions, so these tests exercise
the pure wrapper/args layer without native libraries (unlike
``test_pdf_pages.py``, which needs the real renderer).

Regression class this pins: a refactor of the HTML wrappers or the pandoc
argument list silently dropping the marking — which would un-mark every
artifact the product exports while all visual output stays identical.
"""
from __future__ import annotations

import ast
from pathlib import Path

from app.services.pdf import AI_MARKING, _wrap_html, _wrap_letter_html

_BACKEND = Path(__file__).resolve().parents[2]
_PDF_TREE = ast.parse(
    (_BACKEND / "app" / "services" / "pdf.py").read_text(encoding="utf-8")
)


def test_marking_constant_names_ai_and_review() -> None:
    """The marking must say both halves: AI-assisted AND user-reviewed —
    the second half is the carve-out position's factual basis."""
    assert "AI" in AI_MARKING
    assert "reviewed" in AI_MARKING


def test_cv_wrapper_emits_generator_meta() -> None:
    html = _wrap_html("<p>body</p>", "body{}")
    assert f'<meta name="generator" content="{AI_MARKING}">' in html


def test_letter_wrapper_emits_generator_meta() -> None:
    html = _wrap_letter_html("<p>body</p>", "body{}", lang="fr")
    assert f'<meta name="generator" content="{AI_MARKING}">' in html
    # The lang plumbing must survive the marking addition.
    assert '<html lang="fr">' in html


def test_docx_path_passes_subject_metadata() -> None:
    """AST guard: _render_docx's extra_args must include the --metadata
    flag carrying AI_MARKING (pandoc → docx core properties)."""
    for node in ast.walk(_PDF_TREE):
        if isinstance(node, ast.FunctionDef) and node.name == "_render_docx":
            src_segment = ast.get_source_segment(
                (_BACKEND / "app" / "services" / "pdf.py").read_text(encoding="utf-8"),
                node,
            )
            assert src_segment is not None
            assert "--metadata" in src_segment
            assert "AI_MARKING" in src_segment
            return
    raise AssertionError("_render_docx not found in services/pdf.py")
