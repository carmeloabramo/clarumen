"""Serve a stored artefact (CV / cover-letter / brief, PDF or DOCX) to the client.

Two paths, one contract:
  - **S3 / R2** — ``presigned_get_url`` returns a signed URL and we 307-redirect
    to it. The object streams straight from object storage (``$0`` egress on R2),
    and the signed URL carries the recruiter-friendly download filename +
    content-type via ``ResponseContentDisposition`` / ``ResponseContentType``.
  - **LocalStorage (dev/tests)** — no presign, so we stream the bytes back
    through the app with the same ``Content-Disposition`` / framing headers the
    old ``FileResponse`` set.

Replaces the per-endpoint ``FileResponse(path, ...)`` calls: the DB now stores an
object *key*, not a filesystem path, so serving means "presign or stream", never
"open a file".
"""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.responses import RedirectResponse, Response

from app.services.storage import ObjectNotFound, get_storage


def serve_artifact(
    key: str,
    media_type: str,
    filename: str,
    *,
    disposition: str = "attachment",
    frameable: bool = False,
) -> Response:
    """Redirect to a presigned URL (S3/R2) or stream the bytes (local).

    ``disposition`` is ``"attachment"`` (download) or ``"inline"`` (iframe
    preview). The Content-Disposition also overrides the object's key-derived
    name (e.g. ``{job_id}.pdf``) with the candidate-friendly download name
    (e.g. ``Carmelo_Abramo_CV_Acme.pdf``) — the reason the old code wrapped
    FileResponse, preserved here on both the redirect and stream paths.

    ``frameable=True`` relaxes the framing headers to same-origin so the
    TailoringView / CoverLetterView iframe preview can embed the PDF — the
    security middleware (main.py) otherwise defaults every response to
    ``X-Frame-Options: DENY``. On the redirect path the object is served by R2,
    whose response carries no framing header, so same-origin embedding works
    without ours.
    """
    content_disposition = f'{disposition}; filename="{filename}"'
    storage = get_storage()
    url = storage.presigned_get_url(
        key,
        content_disposition=content_disposition,
        content_type=media_type,
    )
    if url:
        # 307 preserves the method (these routes are GETs) and, unlike 301,
        # is never cached as a permanent redirect — each request re-signs.
        return RedirectResponse(url, status_code=307)

    # Local fallback: stream the bytes through the app.
    try:
        data = storage.get_object(key)
    except ObjectNotFound as e:
        raise HTTPException(status_code=404, detail="Artefact missing from storage") from e
    resp = Response(content=data, media_type=media_type)
    resp.headers["Content-Disposition"] = content_disposition
    if frameable:
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'self'"
        )
    return resp
