from __future__ import annotations

from django.conf import settings
from rest_framework import serializers, status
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
