"""Object storage for generated artefacts (CV/cover-letter/brief PDFs + DOCX).

Replaces the local-disk writes in `services/pdf.py`: on the cloud (Render app,
Cloudflare R2) local disk is ephemeral and per-machine, so artefacts must live
in object storage and the DB stores an object *key*, not a filesystem path.

Two backends behind one interface:
  - `LocalStorage` — filesystem, for local dev and tests (no bucket/network).
  - `S3Storage`    — boto3 against any S3-compatible endpoint (R2 `eu`).

Keys mirror the old on-disk layout `{account_id}/{filename}` so the NAS→R2
migration is a straight prefix copy and account erasure stays a single
`delete_prefix("{account_id}/")`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from botocore.exceptions import ClientError


class ObjectNotFound(Exception):
    """Raised by ``get_object`` when the key has no stored object."""


# S3 error codes that mean "the object/bucket isn't there" rather than a real
# failure — mapped to ObjectNotFound (get_object) or False (exists).
_NOT_FOUND_CODES = {"NoSuchKey", "NoSuchBucket", "404"}


class LocalStorage:
    """Filesystem-backed storage for dev/tests. Keys map to ``root / key``."""

    def __init__(self, root: Path) -> None:
        self._root = Path(root)

    def _path(self, key: str) -> Path:
        return self._root / key

    def put_object(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get_object(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError as e:
            raise ObjectNotFound(key) from e

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete_prefix(self, prefix: str) -> int:
        """Delete every object whose key starts with ``prefix`` (S3 semantics —
        a plain string match, not a directory boundary). Returns the count."""
        if not self._root.exists():
            return 0
        count = 0
        for path in self._root.rglob("*"):
            if not path.is_file():
                continue
            key = path.relative_to(self._root).as_posix()
            if key.startswith(prefix):
                path.unlink()
                count += 1
        return count

    def presigned_get_url(
        self,
        key: str,
        ttl: int = 300,
        *,
        content_disposition: str | None = None,
        content_type: str | None = None,
    ) -> str | None:
        # Local has no presign; the serve endpoint streams via get_object.
        return None


class S3Storage:
    """S3-compatible storage (Cloudflare R2 `eu`, or AWS S3).

    The boto3 client is injected — built once in ``get_storage()`` at runtime,
    or a moto-emulated client in tests — so this class carries no credential or
    network setup of its own.
    """

    def __init__(self, *, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    def put_object(self, key: str, data: bytes, content_type: str) -> None:
        self._client.put_object(
            Bucket=self._bucket, Key=key, Body=data, ContentType=content_type
        )

    def get_object(self, key: str) -> bytes:
        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=key)
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in _NOT_FOUND_CODES:
                raise ObjectNotFound(key) from e
            raise
        return resp["Body"].read()

    def exists(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
            return True
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in _NOT_FOUND_CODES:
                return False
            raise

    def delete_prefix(self, prefix: str) -> int:
        """Delete every object under ``prefix`` (paginated list + batched
        delete, S3's 1000-key cap per delete call). Returns the count."""
        paginator = self._client.get_paginator("list_objects_v2")
        count = 0
        batch: list[dict[str, str]] = []
        for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                batch.append({"Key": obj["Key"]})
                if len(batch) == 1000:
                    self._client.delete_objects(
                        Bucket=self._bucket, Delete={"Objects": batch}
                    )
                    count += len(batch)
                    batch = []
        if batch:
            self._client.delete_objects(Bucket=self._bucket, Delete={"Objects": batch})
            count += len(batch)
        return count

    def presigned_get_url(
        self,
        key: str,
        ttl: int = 300,
        *,
        content_disposition: str | None = None,
        content_type: str | None = None,
    ) -> str | None:
        # ResponseContentDisposition / ResponseContentType are baked into the
        # signed URL so R2 serves the object with the recruiter-friendly
        # download name (e.g. Carmelo_Abramo_CV_Acme.pdf) and correct MIME
        # type — the redirect target replaces what the FileResponse used to
        # set via headers, so the filename survives the presigned hop.
        params: dict[str, str] = {"Bucket": self._bucket, "Key": key}
        if content_disposition is not None:
            params["ResponseContentDisposition"] = content_disposition
        if content_type is not None:
            params["ResponseContentType"] = content_type
        return self._client.generate_presigned_url(
            "get_object",
            Params=params,
            ExpiresIn=ttl,
        )


# Either backend satisfies the same duck-typed interface; callers accept both.
Storage = LocalStorage | S3Storage


@lru_cache(maxsize=1)
def get_storage() -> Storage:
    """The configured storage backend (built once). ``STORAGE_BACKEND=s3``
    selects Cloudflare R2 / S3; anything else uses the local filesystem."""
    from app.config import settings

    if settings.storage_backend == "s3":
        import boto3

        client = boto3.client(
            "s3",
            endpoint_url=settings.storage_endpoint_url or None,
            region_name=settings.storage_region or None,
            aws_access_key_id=settings.storage_access_key or None,
            aws_secret_access_key=settings.storage_secret_key or None,
        )
        return S3Storage(client=client, bucket=settings.storage_bucket)
    return LocalStorage(root=Path(settings.storage_local_root))
