"""Retention sweeper (Phase 12): removes bytes the platform has promised not to keep.

* **Expired files**: a StoredFile whose ``retention_until`` has passed (extracted payloads, by
  default after ``UMBRA_EXTRACTED_RETENTION_HOURS``) has its blob deleted and ``purged_at`` set.
  The row stays, so operations and audit entries still show hash, size and type. Blobs are
  content-addressed, so the same bytes may back another, still-live row (for example an
  evidence item identical to an extracted payload); such a blob is kept.
* **Orphaned blobs**: blobs that no row references, left by a request that failed between
  writing the blob and creating its row. Only blobs older than a grace period are removed, so
  an upload in progress is never raced.
* **Stale temporary files** (``.incoming-*``) older than the grace period.

Evidence originals never carry a retention date and are therefore never touched.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from django.db.models import Q
from django.utils import timezone

from . import storage
from .models import StoredFile

log = logging.getLogger(__name__)
GRACE_SECONDS = 3600


@dataclass
class SweepResult:
    expired_rows: int = 0
    blobs_deleted: int = 0
    blobs_kept_shared: int = 0
    orphans_deleted: int = 0
    temp_deleted: int = 0
    bytes_freed: int = 0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _unlink(path: Any, result: SweepResult) -> bool:
    try:
        size = path.stat().st_size
        path.unlink()
    except FileNotFoundError:
        return False
    result.bytes_freed += size
    return True


def _live(sha256: str, now: datetime) -> bool:
    return StoredFile.objects.filter(sha256=sha256, purged_at__isnull=True).filter(
        Q(retention_until__isnull=True) | Q(retention_until__gte=now)).exists()


def sweep(*, now: datetime | None = None, dry_run: bool = False,
          grace_seconds: int = GRACE_SECONDS) -> SweepResult:
    now = now or timezone.now()
    result = SweepResult()

    expired = StoredFile.objects.filter(retention_until__lt=now, purged_at__isnull=True)
    for sha in expired.values_list("sha256", flat=True).distinct():
        if _live(sha, now):
            result.blobs_kept_shared += 1
        elif dry_run:
            result.blobs_deleted += int(storage.blob_path(sha).exists())
        elif _unlink(storage.blob_path(sha), result):
            result.blobs_deleted += 1
    result.expired_rows = expired.count()
    if not dry_run:
        expired.update(purged_at=now)

    root = storage.blob_root()
    if root.exists():
        cutoff = time.time() - grace_seconds
        known: set[str] | None = None
        for dirpath, _dirs, files in os.walk(root):
            for name in files:
                path = Path(dirpath) / name
                try:
                    if path.stat().st_mtime > cutoff:
                        continue
                except FileNotFoundError:
                    continue
                if name.startswith(".incoming-"):
                    if dry_run or _unlink(path, result):
                        result.temp_deleted += 1
                    continue
                if known is None:
                    known = set(StoredFile.objects.values_list("sha256", flat=True).distinct())
                orphan = len(name) == 64 and name not in known
                if orphan and (dry_run or _unlink(path, result)):
                    result.orphans_deleted += 1
    if not dry_run and (result.blobs_deleted or result.orphans_deleted or result.temp_deleted
                        or result.expired_rows):
        from apps.audit import services as audit

        audit.record("store.sweep", object_type="store",
                     details={"count": result.blobs_deleted + result.orphans_deleted,
                              "reason": "retention"})
    log.info("store sweep", extra=result.as_dict())
    return result
