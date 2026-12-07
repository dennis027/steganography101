"""Content-addressed, write-once blob store (ADR-009).

Blobs live at ``<root>/sha256/ab/cd/<hash>``. Paths derive only from hashes, so
user-supplied names can never influence the filesystem (threat #15). Blobs are
written atomically and made read-only.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

from django.conf import settings


class IntegrityError(Exception):
    """Stored bytes no longer match their content address."""


def _root() -> Path:
    root = Path(settings.UMBRA_STORE_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    return root


def blob_path(sha256: str) -> Path:
    if len(sha256) != 64 or any(ch not in "0123456789abcdef" for ch in sha256):
        raise ValueError("invalid sha256")
    return _root() / "sha256" / sha256[:2] / sha256[2:4] / sha256


def put_bytes(data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    path = blob_path(digest)
    if path.exists():
        return digest
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".incoming-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o440)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return digest


def read_bytes(sha256: str, verify: bool = True) -> bytes:
    data = blob_path(sha256).read_bytes()
    if verify and hashlib.sha256(data).hexdigest() != sha256:
        raise IntegrityError(sha256)
    return data


def verify(sha256: str) -> bool:
    path = blob_path(sha256)
    if not path.exists():
        return False
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest() == sha256
