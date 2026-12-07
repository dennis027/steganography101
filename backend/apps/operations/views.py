from __future__ import annotations

from django.db.models import QuerySet
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework import generics
from rest_framework.pagination import CursorPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import Role
from apps.common.permissions import IsOperator, IsOperatorOrInvestigator
from apps.media_store.services import read_upload
from umbra.core.types import Profile
from umbra.image.algorithms import list_algorithms

from .models import Operation
from .serializers import (
    CapacityRequestSerializer,
    CompareRequestSerializer,
    EmbedRequestSerializer,
    ExtractRequestSerializer,
    OperationSerializer,
)
from .services import stego as stego_svc
from .services.stego import CoverUpload

# Not yet implemented: listed so the UI can label them "Planned" (never selectable).
PLANNED_ALGORITHMS: list[dict] = [
    {"id": "image.ecc.rs.v2", "name": "Reed–Solomon protected embedding", "media": "image",
     "domain": "any", "status": "planned", "phase": 8,
     "summary": "Container v2 with error correction for robustness to mild processing."},
    {"id": "video.frame.lsb.v1", "name": "Lossless video frame LSB", "media": "video",
     "domain": "spatial", "status": "planned", "phase": 9,
     "summary": "Frame-level embedding in lossless (FFV1) video."},
]


class AlgorithmsView(APIView):
    def get(self, request: Request) -> Response:
        available = [dict(a.info.__dict__) for a in list_algorithms()]
        return Response({"algorithms": available + PLANNED_ALGORITHMS})


def _cover(upload, field: str, media: str = "image") -> CoverUpload:  # type: ignore[no-untyped-def]
    from django.conf import settings

    limit = settings.UMBRA_MAX_SYNC_AUDIO_BYTES if media == "audio" else settings.UMBRA_MAX_IMAGE_BYTES
    data = read_upload(upload, limit, field)
    return CoverUpload(data=data, filename=getattr(upload, "name", "") or "")


class CapacityView(APIView):
    permission_classes = [IsOperatorOrInvestigator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "stego"
    media = "image"

    def post(self, request: Request) -> Response:
        ser = CapacityRequestSerializer(data=request.data, context={"media": self.media})
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        out = stego_svc.capacity(request.user, _cover(d["cover"], "cover", self.media),
                                 d["algorithm"], d.get("payload_bytes"), d["encrypted"],
                                 Profile(d["profile"]), payload_kind=d["payload_kind"],
                                 payload_filename=d.get("payload_filename") or "payload.bin",
                                 media=self.media)
        return Response(out)


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class EmbedView(APIView):
    permission_classes = [IsOperator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "stego"
    media = "image"

    def post(self, request: Request) -> Response:
        from django.conf import settings

        ser = EmbedRequestSerializer(data=request.data, context={"media": self.media})
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        payload_data = None
        payload_name = None
        if d.get("payload_file") is not None:
            payload_data = read_upload(d["payload_file"], settings.UMBRA_MAX_PAYLOAD_BYTES,
                                       "payload_file")
            payload_name = d["payload_file"].name
        out = stego_svc.embed(
            request, _cover(d["cover"], "cover", self.media), d["algorithm"],
            text=d.get("text"), payload_data=payload_data, payload_filename=payload_name,
            password=d.get("password") or None, profile=Profile(d["profile"]),
            compress=d["compress"], media=self.media,
        )
        return Response(out, status=201)


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class ExtractView(APIView):
    permission_classes = [IsOperatorOrInvestigator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "stego"
    media = "image"

    def post(self, request: Request) -> Response:
        ser = ExtractRequestSerializer(data=request.data, context={"media": self.media})
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        profile = None if d["profile"] == "auto" else Profile(d["profile"])
        out = stego_svc.extract(request, _cover(d["stego"], "stego", self.media),
                                d.get("algorithm"), password=d.get("password") or None,
                                profile=profile, media=self.media)
        return Response(out)


class AudioCapacityView(CapacityView):
    media = "audio"


class AudioEmbedView(EmbedView):  # type: ignore[misc]
    media = "audio"


class AudioExtractView(ExtractView):  # type: ignore[misc]
    media = "audio"


class OperationPagination(CursorPagination):
    page_size = 25
    max_page_size = 100
    page_size_query_param = "page_size"
    ordering = "-created_at"


def visible_operations(user) -> QuerySet[Operation]:  # type: ignore[no-untyped-def]
    qs = Operation.objects.select_related("user").prefetch_related("files__stored_file")
    if user.has_role(Role.ADMIN, Role.AUDITOR):
        return qs
    return qs.filter(user=user)


class OperationListView(generics.ListAPIView):
    serializer_class = OperationSerializer
    pagination_class = OperationPagination

    def get_queryset(self) -> QuerySet[Operation]:
        qs = visible_operations(self.request.user)
        kind = self.request.query_params.get("kind")
        status = self.request.query_params.get("status")
        if kind:
            qs = qs.filter(kind=kind)
        if status:
            qs = qs.filter(status=status)
        return qs


class OperationDetailView(generics.RetrieveAPIView):
    serializer_class = OperationSerializer
    lookup_url_kwarg = "operation_id"

    def get_queryset(self) -> QuerySet[Operation]:
        return visible_operations(self.request.user)


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class CompareView(APIView):
    """Embed one payload with several algorithms and report verified quality (synchronous)."""

    permission_classes = [IsOperator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "stego"

    def post(self, request: Request) -> Response:
        from django.conf import settings

        ser = CompareRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        payload_data = None
        payload_name = None
        if d.get("payload_file") is not None:
            payload_data = read_upload(d["payload_file"],
                                       settings.UMBRA_MAX_COMPARE_PAYLOAD_BYTES, "payload_file")
            payload_name = d["payload_file"].name
        out = stego_svc.compare(
            request, _cover(d["cover"], "cover"), d.get("algorithms") or None,
            text=d.get("text"), payload_data=payload_data, payload_filename=payload_name,
            password=d.get("password") or None)
        return Response(out)
