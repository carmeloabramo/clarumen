"""Generate pandoc reference .docx files for each CV/letter template.

Run once from the repo root:

    python -m backend.scripts.gen_docx_refs

Outputs (committed to the repo — not regenerated at build time):
  backend/app/templates/cv/{executive_bold,plex_ledger,slate_accent}.docx
  backend/app/templates/letter/{executive_bold,plex_ledger,slate_accent}.docx

Pandoc reads named Word styles (Normal, Heading 1-3, List Bullet, Hyperlink)
from the reference doc and applies them to the generated content. The body of
the reference file is irrelevant — only the style definitions matter.

Limitation: the grey/mono location-date meta line (`.cv h3 + p` in CSS) cannot
be distinguished from body paragraphs in DOCX because pandoc assigns both the
"Normal" style. Everything else — font family, heading hierarchy, accent colour
— matches the corresponding PDF template.
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

_CV_DIR = Path(__file__).resolve().parent.parent / "app" / "templates" / "cv"
_LETTER_DIR = Path(__file__).resolve().parent.parent / "app" / "templates" / "letter"


def _set_font(style, name: str, size_pt: float, bold: bool = False,
              color: tuple[int, int, int] | None = None,
              all_caps: bool = False) -> None:
    font = style.font
    font.name = name
    font.size = Pt(size_pt)
    font.bold = bold
    if color:
        font.color.rgb = RGBColor(*color)
    if all_caps:
        font.all_caps = True


def _build_executive_bold(doc: Document) -> None:
    """Arial throughout; centered bold section headers; no accent colour."""
    # Normal / body text
    normal = doc.styles["Normal"]
    _set_font(normal, "Arial", 10, color=(17, 17, 17))

    h1 = doc.styles["Heading 1"]
    _set_font(h1, "Arial", 26, bold=True, color=(0, 0, 0))
    h1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

    h2 = doc.styles["Heading 2"]
    _set_font(h2, "Arial", 15, bold=True, color=(0, 0, 0))
    h2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    h3 = doc.styles["Heading 3"]
    _set_font(h3, "Arial", 11.5, bold=True, color=(0, 0, 0))
    h3.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

    h4 = doc.styles["Heading 4"]
    _set_font(h4, "Arial", 10, bold=True, color=(0, 0, 0))

    try:
        lb = doc.styles["List Bullet"]
        _set_font(lb, "Arial", 10, color=(17, 17, 17))
    except KeyError:
        pass

    try:
        hl = doc.styles["Hyperlink"]
        _set_font(hl, "Arial", 10, color=(5, 99, 193))
        hl.font.underline = True
    except KeyError:
        pass


def _build_plex_ledger(doc: Document) -> None:
    """IBM Plex Sans; IBM-blue (#0043ce) heading 2; mono keyword tagline."""
    normal = doc.styles["Normal"]
    _set_font(normal, "IBM Plex Sans", 10, color=(22, 22, 26))

    h1 = doc.styles["Heading 1"]
    _set_font(h1, "IBM Plex Sans", 23, bold=True, color=(22, 22, 26))
    h1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

    h2 = doc.styles["Heading 2"]
    _set_font(h2, "IBM Plex Sans", 10.5, bold=True, color=(0, 67, 206), all_caps=True)
    h2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

    h3 = doc.styles["Heading 3"]
    _set_font(h3, "IBM Plex Sans", 11, bold=True, color=(22, 22, 26))

    h4 = doc.styles["Heading 4"]
    _set_font(h4, "IBM Plex Sans", 10, bold=True, color=(57, 57, 57))

    try:
        lb = doc.styles["List Bullet"]
        _set_font(lb, "IBM Plex Sans", 10, color=(22, 22, 26))
    except KeyError:
        pass

    try:
        hl = doc.styles["Hyperlink"]
        _set_font(hl, "IBM Plex Sans", 10, color=(0, 67, 206))
        hl.font.underline = False
    except KeyError:
        pass


def _build_slate_accent(doc: Document) -> None:
    """Lato throughout; slate-teal (#0f4c5c) accent on headings."""
    normal = doc.styles["Normal"]
    _set_font(normal, "Lato", 10, color=(31, 41, 55))

    h1 = doc.styles["Heading 1"]
    _set_font(h1, "Lato", 24, bold=True, color=(15, 23, 42))
    h1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

    h2 = doc.styles["Heading 2"]
    _set_font(h2, "Lato", 10, bold=True, color=(15, 76, 92), all_caps=True)
    h2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT

    h3 = doc.styles["Heading 3"]
    _set_font(h3, "Lato", 11, bold=True, color=(15, 23, 42))

    h4 = doc.styles["Heading 4"]
    _set_font(h4, "Lato", 10, bold=True, color=(55, 65, 81))

    try:
        lb = doc.styles["List Bullet"]
        _set_font(lb, "Lato", 10, color=(31, 41, 55))
    except KeyError:
        pass

    try:
        hl = doc.styles["Hyperlink"]
        _set_font(hl, "Lato", 10, color=(15, 76, 92))
        hl.font.underline = False
    except KeyError:
        pass


_TEMPLATES: dict[str, callable] = {
    "executive_bold": _build_executive_bold,
    "plex_ledger": _build_plex_ledger,
    "slate_accent": _build_slate_accent,
}


def _generate(dest_dir: Path) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    for key, builder in _TEMPLATES.items():
        doc = Document()
        builder(doc)
        out = dest_dir / f"{key}.docx"
        doc.save(str(out))
        print(f"  wrote {out}")


def main() -> None:
    print("Generating CV reference docs…")
    _generate(_CV_DIR)
    print("Generating letter reference docs…")
    _generate(_LETTER_DIR)
    print("Done.")


if __name__ == "__main__":
    main()
