"""Tests for app.services.storage — the object-storage abstraction that
replaces local-disk PDF/DOCX writes for the cloud (Render app + Cloudflare R2).

The LocalStorage backend is exercised directly with a dependency-injected
root, so these run anywhere pytest does — no bucket, no network. The S3/R2
backend shares the same contract; it is covered where a fake S3 is available.

Keys mirror the old on-disk layout `{account_id}/{filename}` so the NAS→R2
copy is a straight prefix copy and account erasure stays a single
`delete_prefix("{account_id}/")`.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

from app.services.storage import LocalStorage, ObjectNotFound, S3Storage, get_storage

_REGION = "eu-central-1"


def test_local_put_then_get_roundtrips_bytes(tmp_path: Path) -> None:
    storage = LocalStorage(root=tmp_path)
    storage.put_object("acct-1/job-9.pdf", b"%PDF-1.7 fake", "application/pdf")
    assert storage.get_object("acct-1/job-9.pdf") == b"%PDF-1.7 fake"


def test_local_exists_is_false_before_and_true_after_put(tmp_path: Path) -> None:
    storage = LocalStorage(root=tmp_path)
    assert storage.exists("acct-1/x.pdf") is False
    storage.put_object("acct-1/x.pdf", b"data", "application/pdf")
    assert storage.exists("acct-1/x.pdf") is True


def test_local_get_missing_raises_object_not_found(tmp_path: Path) -> None:
    storage = LocalStorage(root=tmp_path)
    with pytest.raises(ObjectNotFound):
        storage.get_object("acct-1/missing.pdf")


def test_local_delete_prefix_removes_only_that_account(tmp_path: Path) -> None:
    storage = LocalStorage(root=tmp_path)
    storage.put_object("acct-1/job-1.pdf", b"1", "application/pdf")
    storage.put_object("acct-1/job-2.docx", b"2", "application/octet-stream")
    storage.put_object("acct-2/job-3.pdf", b"3", "application/pdf")

    removed = storage.delete_prefix("acct-1/")

    assert removed == 2
    assert storage.exists("acct-1/job-1.pdf") is False
    assert storage.exists("acct-1/job-2.docx") is False
    assert storage.exists("acct-2/job-3.pdf") is True  # other account untouched


def test_local_delete_prefix_on_missing_prefix_returns_zero(tmp_path: Path) -> None:
    storage = LocalStorage(root=tmp_path)
    assert storage.delete_prefix("ghost/") == 0


def test_local_presigned_get_url_is_none(tmp_path: Path) -> None:
    # Local has no presign; the serve endpoint streams via get_object instead.
    storage = LocalStorage(root=tmp_path)
    storage.put_object("acct-1/x.pdf", b"data", "application/pdf")
    assert storage.presigned_get_url("acct-1/x.pdf") is None


@pytest.fixture
def s3_storage() -> Iterator[S3Storage]:
    with mock_aws():
        client = boto3.client("s3", region_name=_REGION)
        client.create_bucket(
            Bucket="clarumen-test",
            CreateBucketConfiguration={"LocationConstraint": _REGION},
        )
        yield S3Storage(client=client, bucket="clarumen-test")


def test_s3_put_then_get_roundtrips_bytes(s3_storage: S3Storage) -> None:
    s3_storage.put_object("acct-1/job-9.pdf", b"%PDF-1.7 fake", "application/pdf")
    assert s3_storage.get_object("acct-1/job-9.pdf") == b"%PDF-1.7 fake"


def test_s3_get_missing_raises_object_not_found(s3_storage: S3Storage) -> None:
    with pytest.raises(ObjectNotFound):
        s3_storage.get_object("acct-1/missing.pdf")


def test_s3_exists_is_false_before_and_true_after_put(s3_storage: S3Storage) -> None:
    assert s3_storage.exists("acct-1/x.pdf") is False
    s3_storage.put_object("acct-1/x.pdf", b"data", "application/pdf")
    assert s3_storage.exists("acct-1/x.pdf") is True


def test_s3_delete_prefix_removes_only_that_account(s3_storage: S3Storage) -> None:
    s3_storage.put_object("acct-1/job-1.pdf", b"1", "application/pdf")
    s3_storage.put_object("acct-1/job-2.docx", b"2", "application/octet-stream")
    s3_storage.put_object("acct-2/job-3.pdf", b"3", "application/pdf")

    removed = s3_storage.delete_prefix("acct-1/")

    assert removed == 2
    assert s3_storage.exists("acct-1/job-1.pdf") is False
    assert s3_storage.exists("acct-2/job-3.pdf") is True  # other account untouched


def test_s3_presigned_get_url_returns_signed_url(s3_storage: S3Storage) -> None:
    s3_storage.put_object("acct-1/x.pdf", b"data", "application/pdf")
    url = s3_storage.presigned_get_url("acct-1/x.pdf", ttl=120)
    assert url is not None
    assert "acct-1/x.pdf" in url


def test_s3_presigned_get_url_bakes_in_disposition_and_type(s3_storage: S3Storage) -> None:
    """The signed URL carries ResponseContentDisposition / ResponseContentType
    so R2 serves the object with the recruiter-friendly download filename and
    the right MIME — the redirect target that replaces the old FileResponse
    headers. Without these, an R2 download would be named after the raw key
    (`{job_id}.pdf`)."""
    from urllib.parse import parse_qs, urlparse

    s3_storage.put_object("acct-1/x.pdf", b"data", "application/pdf")
    url = s3_storage.presigned_get_url(
        "acct-1/x.pdf",
        content_disposition='attachment; filename="Jane_CV_Acme.pdf"',
        content_type="application/pdf",
    )
    assert url is not None
    qs = parse_qs(urlparse(url).query)
    assert qs["response-content-disposition"][0] == 'attachment; filename="Jane_CV_Acme.pdf"'
    assert qs["response-content-type"][0] == "application/pdf"


def test_get_storage_defaults_to_local() -> None:
    get_storage.cache_clear()
    assert isinstance(get_storage(), LocalStorage)
