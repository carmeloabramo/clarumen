"""Render Markdown CV to PDF via WeasyPrint."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import UUID

from markdown_it import MarkdownIt
from weasyprint import HTML

PDF_DIR = Path(os.environ.get("PDF_DIR", "/data/pdfs"))
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates" / "cv"

VALID_TEMPLATES = {"classic_executive", "modern_minimalist"}


class PDFError(Exception):
    pass


_md = MarkdownIt("commonmark", {"breaks": False, "html": False}).enable("table")


def _wrap_html(body_html: str, css: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>{css}</style>
</head>
<body>
<main class="cv">
{body_html}
</main>
</body>
</html>
"""


def render_cv(*, profile_id: UUID, job_id: UUID, markdown: str, template_key: str) -> str:
    if template_key not in VALID_TEMPLATES:
        raise PDFError(f"Unknown template '{template_key}'")
    css_path = TEMPLATES_DIR / f"{template_key}.css"
    if not css_path.exists():
        raise PDFError(f"CSS template missing: {css_path}")
    css = css_path.read_text(encoding="utf-8")
    body_html = _md.render(markdown)
    html = _wrap_html(body_html, css)

    out_dir = PDF_DIR / str(profile_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{job_id}.pdf"

    try:
        HTML(string=html).write_pdf(str(out_path))
    except Exception as e:  # WeasyPrint raises various
        raise PDFError(str(e)) from e
    return str(out_path)
