"""Guards for render_cover_letter_pdf's template_key contract.

The cover letter inherits the job's `cv_template_used` (cover-letter revamp,
2026-06-12). The column is nullable and written from request bodies, so the
renderer must reject unknown keys loudly (mirroring render_cv) rather than
silently reading a nonexistent CSS file. Validation runs before the lazy
WeasyPrint import, so these tests need no native dependencies.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.services.pdf import PDFError, render_cover_letter_pdf


def test_unknown_template_key_raises() -> None:
    with pytest.raises(PDFError, match="Unknown template"):
        render_cover_letter_pdf(
            account_id=uuid4(), job_id=uuid4(), markdown="Hello",
            template_key="not_a_template",
        )
