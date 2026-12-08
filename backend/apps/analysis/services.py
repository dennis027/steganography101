"""Statistical steganalysis jobs (FR-ANA-01..05).

Submission is synchronous and cheap (sniff, store, queue); the analysis itself
runs in a Celery worker on the ``analysis`` queue. The task receives the
operation ID only (ADR-003). Analysis never needs a password and never
attempts extraction.
"""

from __future__ import annotations

import logging
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.common.errors import ApiProblem
from apps.media_store import services as media_svc
from apps.media_store import storage
from apps.media_store.models import FileRole
from apps.operations.models import (
    FileUse,
    Operation,
    OperationFile,
    OperationKind,
    OperationStatus,
)
from umbra.audio.io import is_wav, load_wav
from umbra.core.errors import UmbraError
from umbra.forensics.filetype import identify
from umbra.image.io import LoadedImage, load_image, save_png

log = logging.getLogger(__name__)

KINDS = {"image": OperationKind.ANALYZE_IMAGE, "audio": OperationKind.ANALYZE_AUDIO}


def _sniff(data: bytes, media: str) -> None:
    ok = is_wav(data) if media == "audio" else identify(data).category == "image"
    if not ok:
        raise ApiProblem("UNSUPPORTED_MEDIA",
                         f"The file is not a supported {media} format", http_status=415)


def submit(request: Any, data: bytes, filename: str, media: str,
           evidence: Any = None, batch: Operation | None = None) -> Operation:
    """Store the suspect file, create a queued operation and dispatch the task after commit."""
    from .tasks import run_analysis

    _sniff(data, media)
    user = request.user
    with transaction.atomic():
        # Evidence is analysed in place: the registered original, never a copy.
        suspect = evidence.stored_file if evidence is not None else media_svc.store(
            data, role=FileRole.ORIGINAL_UPLOAD, user=user, client_filename=filename)
        params: dict[str, Any] = {"media": media, "detectors": ["chi_square", "rs", "spa"]}
        if batch is not None:
            params["batch_id"] = str(batch.id)
        op = Operation.objects.create(kind=KINDS[media], user=user, params=params)
        OperationFile.objects.create(operation=op, stored_file=suspect, use=FileUse.SUSPECT)
        if evidence is not None:
            from apps.cases.models import CustodyAction
            from apps.cases.services import custody

            op.evidence_item = evidence
            op.save(update_fields=["evidence_item"])
            custody(evidence, CustodyAction.ANALYSED, user, operation=op,
                    notes=f"Statistical {media} steganalysis queued")
        op_id = str(op.id)

        def dispatch() -> None:
            res = run_analysis.delay(op_id)
            Operation.objects.filter(pk=op_id).update(celery_task_id=res.id or "")

        transaction.on_commit(dispatch)
    audit.record("analysis.submit", request=request, object_type="operation", object_id=op.id,
                 details={"media": media, "file_sha256": suspect.sha256})
    return op


def _load(data: bytes, media: str):  # type: ignore[no-untyped-def]
    if media == "audio":
        return load_wav(data, max_frames=settings.UMBRA_MAX_ANALYSIS_AUDIO_FRAMES)
    return load_image(data, max_pixels=settings.UMBRA_MAX_ANALYSIS_IMAGE_PIXELS)


def _finish(op: Operation, **fields: Any) -> None:
    for k, v in fields.items():
        setattr(op, k, v)
    op.finished_at = timezone.now()
    op.save()


def execute(operation_id: str) -> None:
    """Run one analysis. Idempotent: a finished operation is left untouched."""
    from umbra.analysis.report import analyze, lsb_plane

    op = Operation.objects.select_related("user").get(pk=operation_id)
    if op.status in (OperationStatus.SUCCEEDED, OperationStatus.FAILED,
                     OperationStatus.CANCELLED):
        return
    op.status, op.started_at, op.progress = OperationStatus.RUNNING, timezone.now(), 10
    op.save(update_fields=["status", "started_at", "progress"])
    media = op.params.get("media", "image")
    suspect = op.files.select_related("stored_file").get(use=FileUse.SUSPECT).stored_file
    try:
        obj = _load(storage.read_bytes(suspect.sha256, verify=True), media)
        report = analyze(obj)
    except UmbraError as exc:
        _finish(op, status=OperationStatus.FAILED, error_code=exc.code,
                error_message=exc.message[:300])
        audit.record("analysis.run", actor=op.user, outcome="FAILURE", object_type="operation",
                     object_id=op.id, details={"error_code": exc.code, "media": media})
        return
    except storage.IntegrityError:
        _finish(op, status=OperationStatus.FAILED, error_code="INTEGRITY_MISMATCH",
                error_message="Stored file failed integrity verification")
        return
    summary = report.to_dict()
    summary["file"] = {"id": str(suspect.id), "sha256": suspect.sha256,
                       "filename": suspect.client_filename}
    with transaction.atomic():
        if isinstance(obj, LoadedImage):
            plane = lsb_plane(obj)
            png = save_png(LoadedImage(plane[:, :, None], None, "PNG", "L"))
            art = media_svc.store(png, role=FileRole.ANALYSIS_ARTEFACT, user=op.user,
                                  client_filename="lsb-plane.png", parent=suspect,
                                  detected_mime="image/png")
            OperationFile.objects.create(operation=op, stored_file=art, use=FileUse.ARTEFACT,
                                         name="lsb_plane")
            summary["artefacts"] = {"lsb_plane": str(art.id)}
        _finish(op, status=OperationStatus.SUCCEEDED, progress=100, result_summary=summary)
    audit.record("analysis.run", actor=op.user, object_type="operation", object_id=op.id,
                 details={"media": media, "verdict": report.verdict,
                          "file_sha256": suspect.sha256,
                          "detectors": ["chi_square", "rs", "spa"]})


def fail_unexpected(operation_id: str) -> None:
    Operation.objects.filter(pk=operation_id, status__in=[OperationStatus.QUEUED,
                                                          OperationStatus.RUNNING]).update(
        status=OperationStatus.FAILED, error_code="INTERNAL_ERROR",
        error_message="The analysis failed unexpectedly", finished_at=timezone.now())
