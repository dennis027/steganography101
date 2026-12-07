"""Robustness matrix jobs (FR-ROB-*): queued; the worker embeds a random probe payload.

No user payload or password is involved: the probe is generated server-side, so
the task arguments are just the operation ID (ADR-003).
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.analysis.services import _sniff
from apps.audit import services as audit
from apps.media_store import services as media_svc
from apps.media_store import storage
from apps.media_store.models import FileRole
from umbra.core.errors import UmbraError
from umbra.image.io import load_image

from ..models import FileUse, Operation, OperationFile, OperationKind, OperationStatus


def submit(request: Any, data: bytes, filename: str, params: dict[str, Any]) -> Operation:
    from ..tasks import run_robustness

    _sniff(data, "image")
    user = request.user
    with transaction.atomic():
        cover = media_svc.store(data, role=FileRole.ORIGINAL_UPLOAD, user=user,
                                client_filename=filename)
        op = Operation.objects.create(kind=OperationKind.ROBUSTNESS_TEST, user=user,
                                      params=params)
        OperationFile.objects.create(operation=op, stored_file=cover, use=FileUse.COVER)
        op_id = str(op.id)

        def dispatch() -> None:
            res = run_robustness.delay(op_id)
            Operation.objects.filter(pk=op_id).update(celery_task_id=res.id or "")

        transaction.on_commit(dispatch)
    audit.record("stego.robustness.submit", request=request, object_type="operation",
                 object_id=op.id, details={"cover_sha256": cover.sha256,
                                           "algorithms": params.get("algorithms") or "all"})
    return op


def execute(operation_id: str) -> None:
    from umbra.robustness import robustness_matrix

    op = Operation.objects.select_related("user").get(pk=operation_id)
    if op.status not in (OperationStatus.QUEUED, OperationStatus.RUNNING):
        return
    op.status, op.started_at, op.progress = OperationStatus.RUNNING, timezone.now(), 1
    op.save(update_fields=["status", "started_at", "progress"])
    cover_file = op.files.select_related("stored_file").get(use=FileUse.COVER).stored_file
    p = op.params

    def progress(frac: float) -> None:
        Operation.objects.filter(pk=op.pk).update(progress=max(1, min(99, int(frac * 100))))

    try:
        img = load_image(storage.read_bytes(cover_file.sha256, verify=True),
                         max_pixels=settings.UMBRA_MAX_ROBUSTNESS_IMAGE_PIXELS)
        rep = robustness_matrix(img, payload_bytes=p.get("payload_bytes", 128),
                                algorithms=p.get("algorithms") or None,
                                ecc_levels=tuple(p.get("ecc_levels") or ("none", "high")),
                                attacks=p.get("attacks") or None, progress=progress)
    except UmbraError as exc:
        op.status, op.error_code, op.error_message = (OperationStatus.FAILED, exc.code,
                                                      exc.message[:300])
        op.finished_at = timezone.now()
        op.save()
        audit.record("stego.robustness", actor=op.user, outcome="FAILURE",
                     object_type="operation", object_id=op.id, details={"error_code": exc.code})
        return
    summary = rep.to_dict()
    summary["image"] = {"width": img.width, "height": img.height, "channels": img.channel_names}
    op.status, op.progress, op.result_summary = OperationStatus.SUCCEEDED, 100, summary
    op.finished_at = timezone.now()
    op.save()
    recovered = sum(c["recovered"] for r in summary["rows"] for c in r["cells"])
    audit.record("stego.robustness", actor=op.user, object_type="operation", object_id=op.id,
                 details={"cover_sha256": cover_file.sha256, "count": recovered})


def fail_unexpected(operation_id: str) -> None:
    Operation.objects.filter(pk=operation_id, status__in=[OperationStatus.QUEUED,
                                                          OperationStatus.RUNNING]).update(
        status=OperationStatus.FAILED, error_code="INTERNAL_ERROR",
        error_message="The robustness test failed unexpectedly", finished_at=timezone.now())
