from __future__ import annotations

from django.conf import settings
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.common.errors import engine_problem
from apps.common.permissions import IsInvestigator
from apps.media_store.services import read_upload
from apps.operations.serializers import OperationSerializer
from umbra.core.errors import UmbraError
from umbra.ml import model as ml

from . import services


class ModelsView(APIView):
    """Model cards for the shipped, hash-pinned models (metadata only; no weights)."""

    def get(self, request: Request) -> Response:
        try:
            cards = ml.list_models()
        except UmbraError as exc:
            raise engine_problem(exc) from None
        return Response({"default": ml.DEFAULT_MODEL, "models": cards})


class ClassifyRequestSerializer(serializers.Serializer):
    file = serializers.FileField()
    model = serializers.ChoiceField(choices=list(ml.PINNED), default=ml.DEFAULT_MODEL)


class ClassifyView(APIView):
    """Queue ML classification of an image. 202 + operation; poll /operations/{id}."""

    permission_classes = [IsInvestigator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analysis"

    def post(self, request: Request) -> Response:
        ser = ClassifyRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        upload = ser.validated_data["file"]
        data = read_upload(upload, settings.UMBRA_MAX_IMAGE_BYTES, "file")
        op = services.submit(request, data, getattr(upload, "name", "") or "",
                             ser.validated_data["model"])
        op.refresh_from_db()
        return Response(OperationSerializer(op).data, status=status.HTTP_202_ACCEPTED)
