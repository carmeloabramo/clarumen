"""Resource guards on CV import and document rendering (pre-launch audit,
2026-11-13, findings #5 and #6).

One request must not be able to stall or exhaust the API for everyone:
* the import endpoint is a plain `def` (threadpool), not a coroutine doing
  synchronous parsing + a model call on the event loop;
* a small upload that expands into a huge job is refused before parsing;
* hand-edited documents are length-capped and renders are rate-limited.
"""
from __future__ import annotations

import ast
import io
import zipfile
from pathlib import Path

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api import career_base as cb
from app.api.jobs import _MAX_DOCUMENT_MD_CHARS, CoverLetterUpdate, TailoredCVUpdate

_BACKEND = Path(__file__).resolve().parents[2]


def _tree(name: str) -> ast.Module:
    return ast.parse((_BACKEND / "app" / "api" / name).read_text(encoding="utf-8"))


def _fn(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} not found")


def _calls(fn: ast.AST, name: str) -> bool:
    return any(
        isinstance(n, ast.Call)
        and (
            (isinstance(n.func, ast.Name) and n.func.id == name)
            or (isinstance(n.func, ast.Attribute) and n.func.attr == name)
        )
        for n in ast.walk(fn)
    )


def test_import_from_file_is_not_a_coroutine() -> None:
    fn = _fn(_tree("career_base.py"), "import_from_file")
    assert isinstance(fn, ast.FunctionDef), (
        "import_from_file must stay a plain `def`: it parses a PDF/DOCX and "
        "makes a synchronous model call, which as `async def` blocks the "
        "event loop for every user."
    )


def test_send_message_runs_classifiers_off_the_event_loop() -> None:
    fn = _fn(_tree("coach.py"), "send_message")
    assert _calls(fn, "run_in_threadpool")
    helper = _fn(fn, "_classify_turn")  # type: ignore[arg-type]
    assert isinstance(helper, ast.FunctionDef)
    assert _calls(helper, "_detect_distress") and _calls(helper, "classify")
    # …and nowhere else in send_message: every call sits inside the helper.
    outside = [
        n for n in ast.walk(fn)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr in {"_detect_distress", "classify"}
        and not (helper.lineno <= n.lineno <= helper.end_lineno)
    ]
    assert outside == []


@pytest.mark.parametrize("name", ["render_cv_unified", "render_cover_letter_doc"])
def test_render_endpoints_are_rate_limited(name: str) -> None:
    assert _calls(_fn(_tree("jobs.py"), name), "_check_render_rate")


@pytest.mark.parametrize("model", [TailoredCVUpdate, CoverLetterUpdate])
def test_document_markdown_is_length_capped(model) -> None:
    model(markdown="x" * _MAX_DOCUMENT_MD_CHARS)
    with pytest.raises(ValidationError):
        model(markdown="x" * (_MAX_DOCUMENT_MD_CHARS + 1))


def _docx_with_member(size: int) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"\0" * size)
    return buf.getvalue()


def test_docx_bomb_is_refused_before_parsing() -> None:
    bomb = _docx_with_member(cb.MAX_DOCX_UNCOMPRESSED_BYTES + 1)
    # The point of the attack: tiny on the wire, huge once inflated.
    assert len(bomb) < cb.MAX_UPLOAD_BYTES
    with pytest.raises(HTTPException) as exc:
        cb._extract_text_from_file("cv.docx", bomb)
    assert exc.value.status_code == 413


def test_docx_that_is_not_a_zip_is_a_clean_422() -> None:
    with pytest.raises(HTTPException) as exc:
        cb._extract_text_from_file("cv.docx", b"not a zip at all")
    assert exc.value.status_code == 422


def test_malformed_pdf_is_a_clean_422() -> None:
    pytest.importorskip("pdfplumber")
    with pytest.raises(HTTPException) as exc:
        cb._extract_text_from_file("cv.pdf", b"%PDF-1.4 garbage")
    assert exc.value.status_code == 422


def test_pdf_over_the_page_cap_is_refused(monkeypatch) -> None:
    pdfplumber = pytest.importorskip("pdfplumber")

    class _Pdf:
        pages = [object()] * (cb.MAX_PDF_PAGES + 1)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(pdfplumber, "open", lambda _f: _Pdf())
    with pytest.raises(HTTPException) as exc:
        cb._extract_text_from_file("cv.pdf", b"%PDF")
    assert exc.value.status_code == 413
