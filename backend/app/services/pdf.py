"""Render Markdown CV / cover-letter to PDF (WeasyPrint) and DOCX (pandoc).

Filename helpers also live here — same module owns "what to call the file
served back to the user" so the convention can't drift between renderers.
"""

from __future__ import annotations

import html as html_mod
import os
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path
from uuid import UUID

from markdown_it import MarkdownIt

from app.services.storage import get_storage

# WeasyPrint is imported lazily inside the render functions that need it
# (render_cv, render_cover_letter_pdf). It pulls in heavy native deps —
# Cairo, Pango, GDK-Pixbuf — that aren't installed in test environments
# or on developer machines that don't render PDFs locally. Same lazy
# pattern as the pandoc subprocess inside `_render_docx`. Keeping the slug + filename
# helpers importable without the native stack means `tests/services/
# test_pdf_slug.py` runs anywhere pytest does.

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates" / "cv"
LETTER_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates" / "letter"

# MIME types stored alongside each object (S3/R2 honour these; LocalStorage
# ignores them). The serve endpoints send the same values as the response
# Content-Type / presigned ResponseContentType.
PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

VALID_TEMPLATES = {"executive_bold", "plex_ledger", "slate_accent"}

# Deterministic salutation + sign-off injected by the letter renderer, both
# localized to the letter's generation language (jobs.cover_letter_language).
# The salutation is a generic greeting (no hiring-manager name — the renderer
# never has it); a candidate who wants a named greeting edits the rendered
# document. Scope: the seven target_language codes the generator accepts. Any
# other code (a detected_language outside the set, regional variants like
# pt-BR) silently degrades to English — extend both dicts before extending
# the language pattern.
LETTER_SALUTATIONS = {
    "en": "Dear Hiring Manager,",
    "it": "Gentile Responsabile delle Assunzioni,",
    "es": "Estimado/a responsable de selección,",
    "fr": "Madame, Monsieur,",
    "de": "Sehr geehrte Damen und Herren,",
    "pt": "Prezado(a) Responsável pela Contratação,",
    "nl": "Geachte heer/mevrouw,",
}

LETTER_SIGNOFFS = {
    "en": "Best regards,",
    "it": "Cordiali saluti,",
    "es": "Atentamente,",
    "fr": "Cordialement,",
    "de": "Mit freundlichen Grüßen,",
    "pt": "Atenciosamente,",
    "nl": "Met vriendelijke groet,",
}


def letter_salutation(language: str | None) -> str:
    return LETTER_SALUTATIONS.get((language or "en").lower(), LETTER_SALUTATIONS["en"])


def letter_signoff(language: str | None) -> str:
    return LETTER_SIGNOFFS.get((language or "en").lower(), LETTER_SIGNOFFS["en"])


class PDFError(Exception):
    pass


# Images are disabled on purpose. The markdown is user- and LLM-authored (a
# prompt-injected job description can steer the tailoring model), and an
# `![](https://…)` would make WeasyPrint fetch that URL server-side: SSRF past
# the guards in services/url_fetch.py, and a zero-click exfiltration channel
# for whatever the model was told to put in the query string. A CV or cover
# letter has no legitimate use for an embedded remote image. With the rule
# off, `![alt](url)` renders as literal text. `_refuse_url_fetch` below is the
# second layer for the same threat.
_md = (
    MarkdownIt("commonmark", {"breaks": False, "html": False})
    .enable("table")
    .disable("image")
)


class _RefusingFetcher:
    """WeasyPrint `url_fetcher` that fetches nothing.

    Every HTML document rendered here is self-contained: inline `<style>`,
    system fonts, no images. Any URL WeasyPrint asks for therefore came from
    untrusted content and is refused — http(s), file:, ftp:, data:, all of
    it. WeasyPrint logs the failure and renders the document without the
    resource.

    An object rather than a plain function because WeasyPrint 70 reads
    `url_fetcher._fail_on_errors` after a fetch raises (False = warn and
    carry on, the 69 behaviour); a bare function has no such attribute and
    turned every refused fetch into an AttributeError that failed the whole
    render. Kept free of a weasyprint import so the module still loads
    without the native libraries.
    """

    _fail_on_errors = False

    def __call__(self, url: str, *args: object, **kwargs: object) -> None:
        raise ValueError(f"remote resources are disabled in rendered documents: {url[:80]}")


_refuse_url_fetch = _RefusingFetcher()

# EU AI Act Art. 50(2) — machine-readable marking of AI-generated output.
# WeasyPrint maps <meta name="generator"> into the PDF info dictionary's
# Creator field, so every exported PDF carries this marking in metadata
# without altering the visible document (the PDF Title stays unset on
# purpose — the artifact is recruiter-facing and the marking belongs in
# machine-readable metadata, not the viewer's title bar). Shipped as
# belt-and-braces alongside the human-review carve-out position in
# docs/17-eu-ai-act-assessment.md §2c, which remains a counsel item.
AI_MARKING = "Clarumen — AI-assisted draft, reviewed by the user"
_GENERATOR_META = f'<meta name="generator" content="{AI_MARKING}">'


def _wrap_html(body_html: str, css: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
{_GENERATOR_META}
<style>{css}</style>
</head>
<body>
<main class="cv">
{body_html}
</main>
</body>
</html>
"""


def _key(account_id: UUID, filename: str) -> str:
    """Object-storage key for a rendered artefact. Mirrors the old on-disk
    layout ``{account_id}/{filename}`` so the NAS→R2 copy is a straight
    prefix move and account erasure stays a single
    ``delete_prefix("{account_id}/")``."""
    return f"{account_id}/{filename}"


# Cap on the last-page text excerpt fed to the condense steer — enough to
# name the spilling sections, not enough to bloat the directive.
_LAST_PAGE_TEXT_CAP = 300


def _last_page_metrics(doc) -> tuple[float | None, str | None]:
    """(fill, text) of the last page: fraction of its height occupied by
    content (0–1], and the text content that sits on it (capped excerpt).

    Both feed the condense steer. Fill translates "3 pages" into "over by
    ~N lines"; the text excerpt tells the model WHERE the overflow
    physically sits — six condense passes on 2026-06-07 all returned 3→3
    because the model cut tokens mid-document while ~5 lines of
    Certifications sat alone on page 3.

    Walks WeasyPrint's laid-out box tree, which is private API and
    version-sensitive — any shape surprise degrades to (None, None) and the
    steer falls back to percentage language. The try/except is load-bearing;
    never let a metrics failure break a render.
    """
    try:
        page = doc.pages[-1]
        page_height = float(page.height)
        if page_height <= 0:
            return None, None
        bottom = 0.0
        texts: list[str] = []
        for box in page._page_box.descendants():
            h = getattr(box, "height", None)
            y = getattr(box, "position_y", None)
            if isinstance(h, (int, float)) and isinstance(y, (int, float)):
                bottom = max(bottom, float(y) + float(h))
            t = getattr(box, "text", None)
            if isinstance(t, str) and t.strip():
                texts.append(t.strip())
        fill = min(1.0, bottom / page_height) if bottom > 0 else None
        text = " ".join(" ".join(texts).split())[:_LAST_PAGE_TEXT_CAP] or None
        return fill, text
    except Exception:
        return None, None


def render_cv(
    *, account_id: UUID, job_id: UUID, markdown: str, template_key: str
) -> tuple[str, int, float | None, str | None]:
    """Render the tailored CV to PDF, store it, and return
    (object_key, page_count, last_page_fill, last_page_text).

    The page count is measured from the laid-out document with the chosen
    template's CSS — the only template-accurate way to know how many pages
    the recruiter will actually receive. Callers use it to warn / offer a
    condense action when the targeted CV exceeds 2 pages. The last-page
    fill (0–1) and text excerpt (both None when unmeasurable) feed the
    condense overage steer.
    """
    if template_key not in VALID_TEMPLATES:
        raise PDFError(f"Unknown template '{template_key}'")
    css_path = TEMPLATES_DIR / f"{template_key}.css"
    if not css_path.exists():
        raise PDFError(f"CSS template missing: {css_path}")
    css = css_path.read_text(encoding="utf-8")
    body_html = _md.render(markdown)
    html = _wrap_html(body_html, css)

    key = _key(account_id, f"{job_id}.pdf")

    try:
        from weasyprint import HTML  # noqa: PLC0415 — lazy native-dep import
    except ImportError as e:
        raise PDFError(
            "PDF export requires WeasyPrint — pip install weasyprint plus the "
            "Cairo / Pango / GDK-Pixbuf system libraries (see backend/Dockerfile)."
        ) from e
    try:
        # Render once, count pages, then write bytes from the same laid-out
        # doc. `write_pdf()` with no target returns the PDF bytes (was: a
        # filesystem path) so the artefact lands in object storage, not on
        # the ephemeral Render disk.
        doc = HTML(string=html, url_fetcher=_refuse_url_fetch).render()
        pages = len(doc.pages)
        fill, last_text = _last_page_metrics(doc)
        data = doc.write_pdf()
        get_storage().put_object(key, data, PDF_MIME)
    except Exception as e:  # WeasyPrint / storage raise various
        raise PDFError(str(e)) from e
    return key, pages, fill, last_text


def render_career_brief_pdf(*, account_id: UUID, markdown: str) -> str:
    """Render the Career Direction Brief markdown into a PDF. Singleton
    per account — the filename is constant (`brief.pdf`) so a recompose
    overwrites the previous render. Reuses `executive_bold.css` (the
    product-default template) so the brief's typography matches the CV;
    the brief is intentionally not template-pickable (single canonical
    artefact, not per-job)."""
    css_path = TEMPLATES_DIR / "executive_bold.css"
    if not css_path.exists():
        raise PDFError(f"CSS template missing: {css_path}")
    css = css_path.read_text(encoding="utf-8")
    body_html = _md.render(markdown)
    html = _wrap_html(body_html, css)

    key = _key(account_id, "brief.pdf")
    try:
        from weasyprint import HTML  # noqa: PLC0415 — lazy native-dep import
    except ImportError as e:
        raise PDFError(
            "PDF export requires WeasyPrint — pip install weasyprint plus the "
            "Cairo / Pango / GDK-Pixbuf system libraries (see backend/Dockerfile)."
        ) from e
    try:
        data = HTML(string=html, url_fetcher=_refuse_url_fetch).write_pdf()
        get_storage().put_object(key, data, PDF_MIME)
    except Exception as e:
        raise PDFError(str(e)) from e
    return key


def letter_chrome_html(
    body_html: str,
    *,
    name: str | None = None,
    contact_bits: list[str] | None = None,
    company: str | None = None,
    job_title: str | None = None,
    job_location: str | None = None,
    salutation: str | None = None,
    signoff: str | None = None,
) -> str:
    """Assemble the letter's inner HTML: letterhead (name, contact band,
    right-aligned job reference) + localized salutation + body + localized
    sign-off. Every interpolated value is escaped — company names and profile
    fields are user/JD data. Missing fields degrade by omission, never by
    emitting an empty element the CSS would still space out."""
    e = html_mod.escape
    children: list[str] = []
    if name:
        children.append(f"<h1>{e(name)}</h1>")
    if contact_bits:
        joined = " · ".join(e(b) for b in contact_bits)
        children.append(f'<p class="contact">{joined}</p>')
    role_line = " — ".join(e(x) for x in (company, job_title) if x)
    ref_rows = [f"<p>{role_line}</p>"] if role_line else []
    if job_location:
        ref_rows.append(f"<p>{e(job_location)}</p>")
    ref = "\n".join(['<div class="ref">', *ref_rows, "</div>"]) if ref_rows else ""
    if children:
        header = "\n".join(["<header>", *children, *([ref] if ref else []), "</header>"])
    else:
        # No name/contact to anchor the letterhead: the header's bottom rule
        # would draw an empty ruled block, so a ref-only letter renders the
        # ref bare (`.letter .ref` styling applies either way).
        header = ref
    sal = f'<p class="salutation">{e(salutation)}</p>' if salutation else ""
    footer = ""
    if signoff and name:
        footer = f'<p class="signoff">{e(signoff)}<br>{e(name)}</p>'
    body = f'<section class="body">\n{body_html}</section>'
    return "\n".join(x for x in (header, sal, body, footer) if x)


def _wrap_letter_html(inner_html: str, css: str, lang: str = "en") -> str:
    # `lang` drives WeasyPrint's hyphenation rules — a German or French
    # letter hyphenated with English patterns breaks words wrongly.
    return f"""<!doctype html>
<html lang="{html_mod.escape(lang, quote=True)}">
<head>
<meta charset="utf-8">
{_GENERATOR_META}
<style>{css}</style>
</head>
<body>
<main class="letter">
{inner_html}
</main>
</body>
</html>
"""


def _letter_css(template_key: str) -> str:
    if template_key not in VALID_TEMPLATES:
        raise PDFError(f"Unknown template '{template_key}'")
    css_path = LETTER_TEMPLATES_DIR / f"{template_key}.css"
    if not css_path.exists():
        raise PDFError(f"CSS template missing: {css_path}")
    return css_path.read_text(encoding="utf-8")


def render_cover_letter_pdf(
    *, account_id: UUID, job_id: UUID, markdown: str,
    template_key: str = "executive_bold",
    name: str | None = None,
    contact_bits: list[str] | None = None,
    company: str | None = None,
    job_title: str | None = None,
    job_location: str | None = None,
    salutation: str | None = None,
    signoff: str | None = None,
    lang: str = "en",
) -> str:
    """Cover letters have no style picker of their own — callers pass the
    job's `cv_template_used` so the letter's typography follows the CV, and
    the executive_bold default covers jobs whose CV was never rendered.
    The letterhead/sign-off chrome is render-time only: `cover_letter_md`
    stays body-only so the editor shows just the letter text."""
    css = _letter_css(template_key)
    inner = letter_chrome_html(
        _md.render(markdown),
        name=name, contact_bits=contact_bits,
        company=company, job_title=job_title, job_location=job_location,
        salutation=salutation, signoff=signoff,
    )
    html = _wrap_letter_html(inner, css, lang)

    key = _key(account_id, f"{job_id}_cover.pdf")
    try:
        from weasyprint import HTML  # noqa: PLC0415 — lazy native-dep import
    except ImportError as e:
        raise PDFError(
            "PDF export requires WeasyPrint — pip install weasyprint plus the "
            "Cairo / Pango / GDK-Pixbuf system libraries (see backend/Dockerfile)."
        ) from e
    try:
        data = HTML(string=html, url_fetcher=_refuse_url_fetch).write_pdf()
        get_storage().put_object(key, data, PDF_MIME)
    except Exception as e:
        raise PDFError(str(e)) from e
    return key


# Lua filter applied to every DOCX conversion: replace each image with its alt
# text. pandoc's docx writer *reads* every image source to embed it under
# word/media/ — local paths included — so `![x](/proc/self/environ)` in a CV
# used to ship the API's environment (every production secret) inside the
# downloaded file, and `![x](http://internal/…)` was a full-read SSRF.
_PANDOC_NO_IMAGES_LUA = """\
function Image(el)
  return el.caption
end
"""

# Input format for untrusted markdown: no raw HTML / TeX / attribute blocks
# (nothing to smuggle a resource reference through), no YAML metadata block
# (a document must not set its own pandoc metadata), and no implicit figures
# (so an image-only paragraph stays a paragraph the filter above can empty,
# on pandoc 2.x and 3.x alike).
_PANDOC_INPUT_FORMAT = (
    "markdown-raw_html-raw_tex-raw_attribute-yaml_metadata_block-implicit_figures"
)
_PANDOC_TIMEOUT_SECONDS = 60


def _render_docx(*, markdown: str, reference_doc: Path | None = None) -> bytes:
    """Convert Markdown to DOCX with the system pandoc binary and return the
    DOCX bytes.

    pandoc writes to a real file (a `--reference-doc` render can't stream to
    stdout reliably), so we render into a private temp directory and read the
    file back — the bytes then go to object storage like the PDFs, never
    touching the ephemeral Render disk. Raises PDFError if pandoc is missing
    or fails so callers get a uniform error type alongside the PDF path.

    Hardening (the markdown is untrusted — user- and LLM-authored):
      * images are stripped by `_PANDOC_NO_IMAGES_LUA`, so pandoc never opens
        a path or URL named by the document;
      * pandoc runs with a minimal environment, NOT the API's — even if a
        future pandoc feature read a file again, /proc/self/environ would hold
        no secrets;
      * argument list, no shell; hard timeout.
    `--sandbox` is deliberately not relied on: on Debian's pandoc 3.1.3 it
    makes the docx writer fail (its data files are not embedded in the
    binary).
    """
    with tempfile.TemporaryDirectory(prefix="docx-") as workdir:
        work = Path(workdir)
        lua_path = work / "no_images.lua"
        lua_path.write_text(_PANDOC_NO_IMAGES_LUA, encoding="utf-8")
        out_path = work / "out.docx"
        # Art. 50(2) marking for DOCX: pandoc maps `subject` metadata into the
        # docx core properties (docProps/core.xml), the DOCX counterpart of the
        # PDF Creator-field marking in _GENERATOR_META above.
        args = [
            "pandoc",
            "--from", _PANDOC_INPUT_FORMAT,
            "--to", "docx",
            "--standalone",
            "--metadata", f"subject:{AI_MARKING}",
            f"--lua-filter={lua_path}",
            f"--output={out_path}",
        ]
        if reference_doc is not None:
            args.append(f"--reference-doc={reference_doc}")
        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": workdir,
            "LANG": "C.UTF-8",
        }
        try:
            subprocess.run(  # noqa: S603 — fixed argv, no shell, untrusted text on stdin only
                args,
                input=markdown.encode("utf-8"),
                env=env,
                cwd=workdir,
                capture_output=True,
                timeout=_PANDOC_TIMEOUT_SECONDS,
                check=True,
            )
            return out_path.read_bytes()
        except subprocess.CalledProcessError as e:
            detail = (e.stderr or b"").decode("utf-8", "replace").strip()[:300]
            raise PDFError(f"DOCX export failed ({detail or e})") from e
        except (OSError, subprocess.SubprocessError) as e:
            raise PDFError(
                "DOCX export failed — is pandoc installed on the server? "
                f"({e})"
            ) from e


def render_cv_docx(
    *, account_id: UUID, job_id: UUID, markdown: str, template_key: str = "executive_bold"
) -> str:
    if template_key not in VALID_TEMPLATES:
        raise PDFError(f"Unknown template '{template_key}'")
    ref_path = TEMPLATES_DIR / f"{template_key}.docx"
    if not ref_path.exists():
        raise PDFError(f"DOCX reference template missing: {ref_path}")
    key = _key(account_id, f"{job_id}.docx")
    data = _render_docx(markdown=markdown, reference_doc=ref_path)
    get_storage().put_object(key, data, DOCX_MIME)
    return key


def letter_chrome_markdown(
    markdown: str,
    *,
    name: str | None = None,
    contact_bits: list[str] | None = None,
    company: str | None = None,
    job_title: str | None = None,
    job_location: str | None = None,
    salutation: str | None = None,
    signoff: str | None = None,
) -> str:
    """DOCX-parity chrome: plain markdown letterhead + salutation + sign-off
    around the body. Unstyled (pandoc's default reference doc), but complete —
    the DOCX is what candidates actually edit/send when a portal demands Word.
    Deliberate divergence from the HTML chrome: the job ref flattens to one
    italic line (company — title — location) instead of the PDF's two-row
    right-aligned block — markdown has no alignment to offer."""
    parts: list[str] = []
    if name:
        parts.append(f"# {name}")
    if contact_bits:
        parts.append(" · ".join(contact_bits))
    ref = " — ".join(x for x in (company, job_title, job_location) if x)
    if ref:
        parts.append(f"*{ref}*")
    parts.append("")
    if salutation:
        parts.append(salutation)
    parts.append(markdown.strip())
    if signoff and name:
        parts.append(f"\n{signoff}\\\n{name}")
    return "\n\n".join(parts).strip() + "\n"


def render_cover_letter_docx(
    *, account_id: UUID, job_id: UUID, markdown: str,
    template_key: str = "executive_bold",
    name: str | None = None,
    contact_bits: list[str] | None = None,
    company: str | None = None,
    job_title: str | None = None,
    job_location: str | None = None,
    salutation: str | None = None,
    signoff: str | None = None,
    lang: str = "en",  # noqa: ARG001 — chrome-kwargs parity; pandoc styling ignores it
) -> str:
    if template_key not in VALID_TEMPLATES:
        raise PDFError(f"Unknown template '{template_key}'")
    ref_path = LETTER_TEMPLATES_DIR / f"{template_key}.docx"
    if not ref_path.exists():
        raise PDFError(f"DOCX reference template missing: {ref_path}")
    key = _key(account_id, f"{job_id}_cover.docx")
    full = letter_chrome_markdown(
        markdown,
        name=name, contact_bits=contact_bits,
        company=company, job_title=job_title, job_location=job_location,
        salutation=salutation, signoff=signoff,
    )
    data = _render_docx(markdown=full, reference_doc=ref_path)
    get_storage().put_object(key, data, DOCX_MIME)
    return key


# ──────────────────────────────────────────────────────────────────────────
# Filename convention
# ──────────────────────────────────────────────────────────────────────────


def _slug(s: str | None) -> str:
    """Slugify for use in download filenames.

    Recruiters routinely receive 200+ CVs all named "cv.pdf" or "resume_v3.pdf".
    A self-identifying filename like "Carmelo_Abramo_CV_Acme.pdf" is
    findable in their inbox, professional, and lets them spot the candidate
    among many. ASCII-only output keeps the name portable across email
    clients + filesystems regardless of the user's locale.
    """
    if not s:
        return ""
    # Decompose accents (é → e), drop combining marks, ASCII-fold.
    decomposed = unicodedata.normalize("NFKD", s)
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii")
    # Replace whitespace with underscore, strip anything that isn't
    # [A-Za-z0-9_-], collapse repeats, trim.
    cleaned = re.sub(r"\s+", "_", ascii_only)
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_-")
    return cleaned


def candidate_filename(
    account_name: str | None,
    company: str | None,
    kind: str,           # "CV" or "cover_letter"
    extension: str,      # "pdf" or "docx"
) -> str:
    candidate = _slug(account_name) or "Candidate"
    company_part = _slug(company) or "company"
    return f"{candidate}_{kind}_{company_part}.{extension}"
