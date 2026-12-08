from __future__ import annotations

from typing import Any

from django.conf import settings
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.common.permissions import IsOperatorOrInvestigator
from apps.media_store.services import read_upload
from apps.operations.serializers import OperationSerializer

from . import services


class AnalysisRequestSerializer(serializers.Serializer):
    file = serializers.FileField()


class ImageAnalysisView(APIView):
    """Queue statistical steganalysis (chi-square, RS, SPA) of an uploaded file. 202 + operation."""

    permission_classes = [IsOperatorOrInvestigator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analysis"
    media = "image"

    def post(self, request: Request) -> Response:
        ser = AnalysisRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        upload = ser.validated_data["file"]
        limit = (settings.UMBRA_MAX_AUDIO_BYTES if self.media == "audio"
                 else settings.UMBRA_MAX_IMAGE_BYTES)
        data = read_upload(upload, limit, "file")
        op = services.submit(request, data, getattr(upload, "name", "") or "", self.media)
        op.refresh_from_db()
        return Response(OperationSerializer(op).data, status=status.HTTP_202_ACCEPTED)


class AudioAnalysisView(ImageAnalysisView):
    media = "audio"


# ---- batch -----------------------------------------------------------------------------------

class BatchCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")


def _batch_json(b: Any) -> dict[str, Any]:
    from . import batch as svc

    rows = []
    for m in svc.members(b):
        f = next((x.stored_file for x in m.files.all() if x.use == "SUSPECT"), None)
        rs = m.result_summary
        rows.append({"id": str(m.id), "status": m.status, "media": m.params.get("media"),
                     "filename": f.client_filename if f else "", "sha256": f.sha256 if f else "",
                     "verdict": rs.get("verdict"), "estimated_rate": rs.get("estimated_rate"),
                     "error_code": m.error_code})
    return {"id": str(b.id), "name": b.params.get("name", ""), "status": b.status,
            "sealed": bool(b.params.get("sealed")), "progress": b.progress,
            "created_at": b.created_at, "finished_at": b.finished_at,
            "summary": b.result_summary or svc.summarise(b), "max_files": svc.max_files(),
            "items": rows}


def _get_batch(request: Request, pk: str) -> Any:
    from django.shortcuts import get_object_or_404

    from apps.operations.models import OperationKind
    from apps.operations.views import visible_operations

    return get_object_or_404(visible_operations(request.user).filter(kind=OperationKind.BATCH_SCAN),
                             pk=pk)


class BatchCreateView(APIView):
    permission_classes = [IsOperatorOrInvestigator]

    def post(self, request: Request) -> Response:
        from . import batch as svc

        ser = BatchCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        b = svc.create(request, ser.validated_data["name"].strip())
        return Response(_batch_json(b), status=status.HTTP_201_CREATED)


class BatchDetailView(APIView):
    permission_classes = [IsOperatorOrInvestigator]

    def get(self, request: Request, pk: str) -> Response:
        return Response(_batch_json(_get_batch(request, pk)))


class BatchFileView(APIView):
    permission_classes = [IsOperatorOrInvestigator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "batch"

    def post(self, request: Request, pk: str) -> Response:
        from . import batch as svc

        b = _get_batch(request, pk)
        if b.user_id != request.user.pk:
            raise PermissionDenied("Only the batch owner can add files.")
        ser = AnalysisRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        upload = ser.validated_data["file"]
        data = read_upload(upload, max(settings.UMBRA_MAX_AUDIO_BYTES, settings.UMBRA_MAX_IMAGE_BYTES),
                           "file")
        op = svc.add_file(request, b, data, getattr(upload, "name", "") or "")
        return Response({"id": str(op.id), "status": op.status}, status=status.HTTP_202_ACCEPTED)


class BatchSealView(APIView):
    permission_classes = [IsOperatorOrInvestigator]

    def post(self, request: Request, pk: str) -> Response:
        from . import batch as svc

        b = _get_batch(request, pk)
        if b.user_id != request.user.pk:
            raise PermissionDenied("Only the batch owner can start it.")
        return Response(_batch_json(svc.seal(request, b)))
