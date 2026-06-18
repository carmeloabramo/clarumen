"""The `auto` flag on the CV / cover-letter render request models.

Set by the editor's debounced auto-render so a background re-render can suppress
its per-render `JobEvent` (the skip is a one-line `if not body.auto:` in the
render endpoints). Tested at the model level — these api tests boot no DB,
matching test_job_update_comp.py.
"""
from __future__ import annotations

import pytest

# Importing app.api.jobs transitively imports app.agents -> anthropic, which
# isn't installed in every dev env; skip cleanly there (CI has the SDK).
pytest.importorskip("anthropic")

from app.api.jobs import CoverLetterRenderBody, CvRenderBody  # noqa: E402


def test_cv_render_auto_defaults_false() -> None:
    # Manual renders must keep logging their JobEvent.
    assert CvRenderBody(format="pdf").auto is False


def test_cv_render_auto_accepts_true() -> None:
    m = CvRenderBody(format="pdf", template_key="executive_bold", auto=True)
    assert m.auto is True


def test_cover_letter_render_auto_defaults_false() -> None:
    assert CoverLetterRenderBody(format="pdf").auto is False


def test_cover_letter_render_auto_accepts_true() -> None:
    assert CoverLetterRenderBody(format="pdf", auto=True).auto is True
