"""Tests for the page-count return value of app.services.pdf.render_cv.

The tailored CV that gets sent to employers must fit 2 pages. render_cv
measures the real, template-laid-out page count so the API/UI can warn and
offer a condense action. These tests pin that measurement: a short CV is one
page, a long one overflows.

WeasyPrint pulls in native deps (Cairo / Pango / GDK-Pixbuf) that aren't
present on every dev machine — `importorskip` skips cleanly when the stack
is absent (same spirit as the lazy import inside render_cv itself).
"""

from __future__ import annotations

from uuid import uuid4

import pytest

pytest.importorskip("weasyprint")

from app.services import pdf  # noqa: E402  (after importorskip)


def test_render_cv_short_is_single_page(local_storage) -> None:
    md = (
        "# Jane Doe\n\n"
        "San Francisco, jane@example.com\n\n"
        "## Summary\n\nSenior engineer with a short, focused CV.\n\n"
        "## Experience\n\n"
        "- Led a small team and shipped one thing.\n"
    )
    aid, jid = uuid4(), uuid4()
    key, pages, fill, last_text = pdf.render_cv(
        account_id=aid, job_id=jid, markdown=md, template_key="slate_accent"
    )
    # render_cv now returns the object key and writes the bytes to storage.
    assert key == f"{aid}/{jid}.pdf"
    assert local_storage.exists(key)
    assert local_storage.get_object(key).startswith(b"%PDF")
    assert pages == 1
    # Single page: the "last page" is the whole document — its text must
    # contain a known string (pins the text-extraction walk).
    assert last_text is not None and "Jane Doe" in last_text
    # Short content on a single page: fill is measured and clearly partial.
    # This pins _last_page_fill against WeasyPrint internals drift — if an
    # upgrade breaks the box-tree walk, this fails in CI rather than silently
    # degrading every condense steer to the pct fallback.
    assert fill is not None and 0 < fill < 0.9


def test_render_cv_executive_bold_template(local_storage) -> None:
    """The third template (2026-06-07, mirrors the user's hand-made Arial CV)
    must render — a missing/broken CSS file raises PDFError at request time.
    Uses the full v11 header shape (name / subtitle / contact) so the
    contact-band selector path is laid out."""
    # v14 hand-made header shape: name / tagline / headingless summary /
    # hr-fenced contact band / Experience.
    md = (
        "# Jane Doe\n\n"
        "**Platform Strategy | Transformation | Delivery**\n\n"
        "Senior engineer with a short, focused CV.\n\n"
        "---\n\n"
        "Amsterdam · jane@example.com · +31 6 000\n\n"
        "---\n\n"
        "## Experience\n\n"
        "### Acme — Platform Lead\n\n"
        "Amsterdam | Jan 2020 – Present\n\n"
        "- Led a small team and shipped one thing.\n"
    )
    key, pages, fill, _last_text = pdf.render_cv(
        account_id=uuid4(), job_id=uuid4(), markdown=md, template_key="executive_bold"
    )
    assert key.endswith(".pdf")
    assert local_storage.exists(key)
    assert pages == 1
    assert fill is not None and 0 < fill < 0.9


def test_render_cv_long_overflows_multiple_pages(local_storage) -> None:
    bullets = "\n".join(
        f"- Bullet number {i} with enough descriptive text to occupy a full "
        "line of horizontal space on an A4 page."
        for i in range(200)
    )
    md = "# Jane Doe\n\n## Experience\n\n" + bullets + "\n"
    # Template choice is incidental here — 200 bullets overflow under any of
    # the three sheets; plex_ledger just exercises a non-default one.
    _path, pages, fill, last_text = pdf.render_cv(
        account_id=uuid4(), job_id=uuid4(), markdown=md, template_key="plex_ledger"
    )
    assert pages >= 3
    assert fill is not None and 0 < fill <= 1
    # The overflow-page excerpt names what spills — the condense steer's
    # critical input. The last bullets land on the last page.
    assert last_text is not None and "Bullet number" in last_text
