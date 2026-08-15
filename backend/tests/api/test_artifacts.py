"""Tests for app.api.artifacts.serve_artifact — the shared "serve a stored
artefact" helper that replaced the per-endpoint FileResponse(path) calls after
the object-storage migration.

Two paths, one contract:
  - LocalStorage (dev/tests) has no presign, so the helper streams the bytes
    back through the app with a Content-Disposition header. An absent key 404s.
  - S3/R2 returns a presigned URL, so the helper 307-redirects to it and never
    reads the bytes itself.

The `local_storage` fixture (tests/conftest.py) points the cached backend at a
tmp dir; the S3 case installs a moto-backed S3Storage as the cached backend so
`serve_artifact` (which calls `get_storage()`) takes the redirect path.
"""

from __future__ import annotations

from collections.abc import Iterator

import boto3
import pytest
from fastapi import HTTPException
from fastapi.responses import RedirectResponse
from moto import mock_aws

from app.api.artifacts import serve_artifact
from app.services import storage as storage_mod
from app.services.pdf import DOCX_MIME, PDF_MIME

_REGION = "eu-central-1"


def test_local_streams_bytes_with_download_disposition(local_storage) -> None:
    local_storage.put_object("acct/job.pdf", b"%PDF-1.7 fake", PDF_MIME)
    resp = serve_artifact("acct/job.pdf", PDF_MIME, "Jane_CV_Acme.pdf")
    assert resp.status_code == 200
    assert resp.body == b"%PDF-1.7 fake"
    assert resp.media_type == PDF_MIME
    # Friendly download name survives on the local stream path.
    assert resp.headers["Content-Disposition"] == 'attachment; filename="Jane_CV_Acme.pdf"'


def test_local_missing_key_raises_404(local_storage) -> None:
    with pytest.raises(HTTPException) as exc:
        serve_artifact("acct/absent.pdf", PDF_MIME, "x.pdf")
    assert exc.value.status_code == 404


def test_local_docx_default_is_attachment_not_frameable(local_storage) -> None:
    local_storage.put_object("acct/job.docx", b"PK\x03\x04", DOCX_MIME)
    resp = serve_artifact("acct/job.docx", DOCX_MIME, "Jane_CV.docx")
    assert resp.headers["Content-Disposition"].startswith("attachment;")
    assert "X-Frame-Options" not in resp.headers


@pytest.fixture
def s3_backend(monkeypatch) -> Iterator[None]:
    """Configure the cached get_storage() backend as moto-backed S3 so
    serve_artifact takes the presigned-redirect path. Driving the real
    factory (not a hand-built instance) is what matters — serve_artifact
    binds `get_storage` at import, and clearing its lru_cache here is what
    makes its next call return the S3 backend."""
    from app.config import settings

    with mock_aws():
        client = boto3.client("s3", region_name=_REGION)
        client.create_bucket(
            Bucket="clarumen-test",
            CreateBucketConfiguration={"LocationConstraint": _REGION},
        )
        monkeypatch.setattr(settings, "storage_backend", "s3")
        monkeypatch.setattr(settings, "storage_bucket", "clarumen-test")
        monkeypatch.setattr(settings, "storage_region", _REGION)
        storage_mod.get_storage.cache_clear()
        try:
            yield
        finally:
            storage_mod.get_storage.cache_clear()


def test_s3_redirects_to_presigned_url(s3_backend) -> None:
    # The object need not exist for a presign; serve_artifact must not read it.
    resp = serve_artifact(
        "acct/job.pdf", PDF_MIME, "Jane_CV_Acme.pdf", disposition="inline", frameable=True,
    )
    assert isinstance(resp, RedirectResponse)
    assert resp.status_code == 307
    location = resp.headers["location"]
    assert "acct/job.pdf" in location
    # The friendly filename + type ride the signed URL, not response headers.
    assert "response-content-disposition" in location
