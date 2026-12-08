"""Batch steganalysis: one parent BATCH_SCAN operation, one ordinary analysis per file.

Files are added one request at a time (the per-request upload limits stay as they are), then the
batch is sealed. It completes when it is sealed and every member has finished; the last member
to finish (or the seal, if all are already done) writes the summary and sends one notification.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.common.errors import ApiProblem
from apps.operations.models import Operation, OperationKind, OperationStatus
from umbra.audio.io import is_wav

from . import services

TERMINAL = (OperationStatus.SUCCEEDED, OperationStatus.FAILED, OperationStatus.CANCELLED)
FLAG_VERDICTS = {"WEAK", "MODERATE", "STRONG"}


def max_files() -> int:
    return int(getattr(settings, "UMBRA_BATCH_MAX_FILES", 50))


def create(request: Any, name: str) -> Operation:
    op = Operation.objects.create(kind=OperationKind.BATCH_SCAN, user=request.user,
                                  status=OperationStatus.RUNNING, started_at=timezone.now(),
                                  params={"name": name[:80], "sealed": False})
    audit.record("analysis.batch.create", request=request, object_type="operation", object_id=op.id)
    return op


def members(batch: Operation) -> Any:
    return (Operation.objects.filter(params__batch_id=str(batch.id))
            .prefetch_related("files__stored_file").order_by("created_at"))


def add_file(request: Any, batch: Operation, data: bytes, filename: str) -> Operation:
    if batch.params.get("sealed") or batch.status in TERMINAL:
        raise ApiProblem("CONFLICT", "This batch is closed", http_status=409)
    if members(batch).count() >= max_files():
        raise ApiProblem("LIMIT_REACHED", "Batch is full",
                         f"A batch holds at most {max_files()} files.", 409)
    media = "audio" if is_wav(data) else "image"
    if media == "image" and len(data) > settings.UMBRA_MAX_IMAGE_BYTES:
        raise ApiProblem("PAYLOAD_TOO_LARGE", "Image too large",
                         f"Images are limited to {settings.UMBRA_MAX_IMAGE_BYTES} bytes.", 413)
    return services.submit(request, data, filename, media, batch=batch)


def seal(request: Any, batch: Operation) -> Operation:
    if not members(batch).exists():
        raise ApiProblem("VALIDATION_ERROR", "Add at least one file before starting",
                         http_status=400)
    Operation.objects.filter(pk=batch.pk).update(params={**batch.params, "sealed": True})
    audit.record("analysis.batch.seal", request=request, object_type="operation",
                 object_id=batch.id, details={"count": members(batch).count()})
    _refresh(str(batch.id))
    batch.refresh_from_db()
    return batch


def summarise(batch: Operation) -> dict[str, Any]:
    rows = list(members(batch))
    verdicts = Counter(m.result_summary.get("verdict", "") for m in rows
                       if m.status == OperationStatus.SUCCEEDED)
    return {"total": len(rows),
            "succeeded": sum(m.status == OperationStatus.SUCCEEDED for m in rows),
            "failed": sum(m.status == OperationStatus.FAILED for m in rows),
            "pending": sum(m.status not in TERMINAL for m in rows),
            "flagged": sum(n for v, n in verdicts.items() if v in FLAG_VERDICTS),
            "verdicts": dict(verdicts)}


def _refresh(batch_id: str) -> bool:
    """Complete the batch if it is sealed and every member is done. Returns True if completed."""
    with transaction.atomic():
        batch = Operation.objects.select_for_update().filter(
            pk=batch_id, kind=OperationKind.BATCH_SCAN).first()
        if batch is None or batch.status in TERMINAL or not batch.params.get("sealed"):
            return False
        summary = summarise(batch)
        if summary["pending"]:
            batch.progress = int(100 * (summary["total"] - summary["pending"]) / summary["total"])
            batch.save(update_fields=["progress"])
            return False
        batch.status, batch.progress, batch.finished_at = OperationStatus.SUCCEEDED, 100, timezone.now()
        batch.result_summary = summary
        batch.save(update_fields=["status", "progress", "finished_at", "result_summary"])
    from apps.notifications.services import operation_finished

    operation_finished(batch_id)
    return True


def child_finished(operation_id: str) -> None:
    op = Operation.objects.filter(pk=operation_id).only("params").first()
    if op is not None and op.params.get("batch_id"):
        _refresh(op.params["batch_id"])
