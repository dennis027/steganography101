"""Registering and serving stored files."""

from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.http import HttpResponse
from django.utils import timezone

from apps.common.errors import ApiProblem
from umbra.forensics.filetype import identify

from . import storage
from .models import FileRole, MediaKind, StoredFile

_CATEGORY_TO_KIND = {
    "image": MediaKind.IMAGE, "audio": MediaKind.AUDIO, "video": MediaKind.VIDEO,
    "document": MediaKind.DOCUMENT, "archive": MediaKind.ARCHIVE, "text": MediaKind.TEXT,
}


def read_upload(upload: UploadedFile | None, max_bytes: int, field: str = "file") -> bytes:
    """Read an upload fully, enforcing the size cap while streaming."""
    if upload is None:
        raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                         errors={field: ["This file is required."]})
    if upload.size is not None and upload.size > max_bytes:
        raise ApiProblem("PAYLOAD_TOO_LARGE", "Upload too large",
                         f"Maximum size is {max_bytes} bytes.", 413)
    chunks = []
    total = 0
    for chunk in upload.chunks():
        total += len(chunk)
        if total > max_bytes:
            raise ApiProblem("PAYLOAD_TOO_LARGE", "Upload too large",
                             f"Maximum size is {max_bytes} bytes.", 413)
        chunks.append(chunk)
    return b"".join(chunks)


def store(
    data: bytes,
    *,
    role: str,
    user: Any,
    client_filename: str = "",
    media_props: dict[str, Any] | None = None,
    parent: StoredFile | None = None,
    detected_mime: str | None = None,
    retention: timedelta | None = None,
) -> StoredFile:
    from umbra.core.sanitize import sanitize_filename

    digest = storage.put_bytes(data)
    ft = identify(data)
    return StoredFile.objects.create(
        sha256=digest,
        md5=hashlib.md5(data, usedforsecurity=False).hexdigest(),
        size_bytes=len(data),
        detected_mime=detected_mime or ft.mime,
        client_filename=sanitize_filename(client_filename, fallback="") if client_filename else "",
        media_kind=_CATEGORY_TO_KIND.get(ft.category, MediaKind.OTHER),
        media_props=media_props or {},
        role=role,
        parent=parent,
        created_by=user,
        retention_until=(timezone.now() + retention) if retention else None,
    )


def extracted_payload_retention() -> timedelta:
    return timedelta(hours=getattr(settings, "UMBRA_EXTRACTED_RETENTION_HOURS", 24))


def download_response(f: StoredFile) -> HttpResponse:
    """Serve a stored file safely (NFR-SEC-04): attachment, nosniff, no inline rendering."""
    from urllib.parse import quote

    if f.purged_at is not None:
        raise ApiProblem("EXPIRED", "This file has expired",
                         "Its retention period ended and its contents were deleted.", 410)
    data = storage.read_bytes(f.sha256, verify=True)
    is_payload = f.role == FileRole.EXTRACTED_PAYLOAD
    content_type = "application/octet-stream" if is_payload else (
        f.detected_mime if f.detected_mime in {"image/png", "image/bmp", "audio/wav",
                                               "application/pdf", "application/json",
                                               "video/x-matroska"}
        else "application/octet-stream")
    name = f.client_filename or f"{f.role.lower()}-{f.sha256[:12]}"
    ascii_name = name.encode("ascii", "replace").decode().replace('"', "_").replace("?", "_")
    resp = HttpResponse(data, content_type=content_type)
    resp["Content-Disposition"] = (
        f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(name)}'
    )
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp["Cache-Control"] = "private, no-store"
    resp["X-Umbra-SHA256"] = f.sha256
    return resp
