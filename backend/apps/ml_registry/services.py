"""ML steganalysis jobs (FR-ML-*). Same shape as statistical analysis: submit → queue → task.

Models are loaded only through ``umbra.ml.model.load``, which verifies the
pinned SHA-256 before parsing; a mismatch fails the job with MODEL_INTEGRITY.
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
from apps.operations.models import (
    FileUse,
    Operation,
    OperationFile,
    OperationKind,
    OperationStatus,
)
from umbra.core.errors import UmbraError
from umbra.image.io import load_image
from umbra.ml import model as ml


def submit(request: Any, data: bytes, filename: str, model_id: str,
           evidence: Any = None) -> Operation:
    from .tasks import run_classify

    _sniff(data, "image")
    user = request.user
    with transaction.atomic():
        # Evidence is analysed in place: the registered original, never a copy.
        suspect = evidence.stored_file if evidence is not None else media_svc.store(
            data, role=FileRole.ORIGINAL_UPLOAD, user=user, client_filename=filename)
        op = Operation.objects.create(kind=OperationKind.ML_CLASSIFY, user=user,
                                      algorithm_id=model_id, params={"model": model_id})
        OperationFile.objects.create(operation=op, stored_file=suspect, use=FileUse.SUSPECT)
        if evidence is not None:
            from apps.cases.models import CustodyAction
            from apps.cases.services import custody

            op.evidence_item = evidence
            op.save(update_fields=["evidence_item"])
            custody(evidence, CustodyAction.ANALYSED, user, operation=op,
                    notes=f"ML classification ({model_id}) queued")
        op_id = str(op.id)

        def dispatch() -> None:
            res = run_classify.delay(op_id)
            Operation.objects.filter(pk=op_id).update(celery_task_id=res.id or "")

        transaction.on_commit(dispatch)
    audit.record("ml.submit", request=request, object_type="operation", object_id=op.id,
                 details={"model": model_id, "file_sha256": suspect.sha256})
    return op


def _finish(op: Operation, **fields: Any) -> None:
    for k, v in fields.items():
        setattr(op, k, v)
    op.finished_at = timezone.now()
    op.save()


def execute(operation_id: str) -> None:
    op = Operation.objects.select_related("user").get(pk=operation_id)
    if op.status not in (OperationStatus.QUEUED, OperationStatus.RUNNING):
        return
    op.status, op.started_at, op.progress = OperationStatus.RUNNING, timezone.now(), 10
    op.save(update_fields=["status", "started_at", "progress"])
    model_id = op.params.get("model", ml.DEFAULT_MODEL)
    suspect = op.files.select_related("stored_file").get(use=FileUse.SUSPECT).stored_file
    try:
        img = load_image(storage.read_bytes(suspect.sha256, verify=True),
                         max_pixels=settings.UMBRA_MAX_ANALYSIS_IMAGE_PIXELS)
        res = ml.classify(img, model_id)
    except UmbraError as exc:
        _finish(op, status=OperationStatus.FAILED, error_code=exc.code,
                error_message=exc.message[:300])
        audit.record("ml.classify", actor=op.user, outcome="FAILURE", object_type="operation",
                     object_id=op.id, details={"error_code": exc.code, "model": model_id})
        return
    except storage.IntegrityError:
        _finish(op, status=OperationStatus.FAILED, error_code="INTEGRITY_MISMATCH",
                error_message="Stored file failed integrity verification")
        return
    summary = res.to_dict()
    summary["file"] = {"id": str(suspect.id), "sha256": suspect.sha256,
                       "filename": suspect.client_filename}
    summary["model_card"] = {k: v for k, v in ml.load(model_id).card().items()
                             if k in {"metrics", "training", "intended_use", "kind",
                                      "feature_set", "calibration", "n_trees", "n_features"}}
    _finish(op, status=OperationStatus.SUCCEEDED, progress=100, result_summary=summary)
    audit.record("ml.classify", actor=op.user, object_type="operation", object_id=op.id,
                 details={"model": model_id, "file_sha256": suspect.sha256,
                          "verdict": res.label, "sha256": res.model_sha256})


def fail_unexpected(operation_id: str) -> None:
    Operation.objects.filter(pk=operation_id, status__in=[OperationStatus.QUEUED,
                                                          OperationStatus.RUNNING]).update(
        status=OperationStatus.FAILED, error_code="INTERNAL_ERROR",
        error_message="The classification failed unexpectedly", finished_at=timezone.now())
