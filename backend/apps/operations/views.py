from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from django.http import StreamingHttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework import generics
from rest_framework.pagination import CursorPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import Role
from apps.audit import services as audit
from apps.common.csv_export import csv_response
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
PLANNED_ALGORITHMS: list[dict] = []


class AlgorithmsView(APIView):
    def get(self, request: Request) -> Response:
        available = [dict(a.info.__dict__) for a in list_algorithms()]
        return Response({"algorithms": available + PLANNED_ALGORITHMS})


def _cover(upload, field: str, media: str = "image") -> CoverUpload:  # type: ignore[no-untyped-def]
    from django.conf import settings

    limit = {"audio": settings.UMBRA_MAX_SYNC_AUDIO_BYTES,
             "video": settings.UMBRA_MAX_SYNC_VIDEO_BYTES}.get(media, settings.UMBRA_MAX_IMAGE_BYTES)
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
                                 media=self.media, ecc=d["ecc"])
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
            compress=d["compress"], media=self.media, ecc=d["ecc"],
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


class RobustnessView(APIView):
    """Queue a robustness matrix for an image cover. 202 + operation; poll /operations/{id}."""

    permission_classes = [IsOperator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "stego"

    def post(self, request: Request) -> Response:
        from rest_framework import status as http

        from .serializers import RobustnessRequestSerializer
        from .services import robustness

        ser = RobustnessRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        cover = _cover(d["cover"], "cover")
        op = robustness.submit(request, cover.data, cover.filename, {
            "payload_bytes": d["payload_bytes"], "algorithms": d.get("algorithms") or [],
            "ecc_levels": d.get("ecc_levels") or ["none", "high"],
            "attacks": d.get("attacks") or []})
        op.refresh_from_db()
        return Response(OperationSerializer(op).data, status=http.HTTP_202_ACCEPTED)


class AttacksView(APIView):
    def get(self, request: Request) -> Response:
        from umbra.codec.ecc import LEVELS
        from umbra.robustness import ATTACKS

        return Response({"attacks": [{"id": k, "label": v[0]} for k, v in ATTACKS.items()],
                         "ecc_levels": [{"id": k, "parity_bytes": v} for k, v in LEVELS.items()]})


class AudioCapacityView(CapacityView):
    media = "audio"


class AudioEmbedView(EmbedView):
    media = "audio"


class AudioExtractView(ExtractView):
    media = "audio"


class VideoCapacityView(CapacityView):
    media = "video"


class VideoEmbedView(EmbedView):
    media = "video"


class VideoExtractView(ExtractView):
    media = "video"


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
        return filter_operations(visible_operations(self.request.user), self.request.query_params)


def filter_operations(qs: QuerySet[Operation], p: Any) -> QuerySet[Operation]:
    if p.get("kind"):
        qs = qs.filter(kind=p["kind"])
    if p.get("status"):
        qs = qs.filter(status=p["status"])
    return qs


class OperationExportView(APIView):
    """CSV of the operations the caller may see, with the list's filters."""

    def get(self, request: Request) -> StreamingHttpResponse:
        qs = filter_operations(visible_operations(request.user), request.query_params) \
            .order_by("-created_at")
        total = qs.count()
        audit.record("export.csv", request=request, object_type="operation",
                     details={"kind": "operations", "count": total})
        rows = ([o.created_at, o.id, o.kind, o.status, o.algorithm_id, o.encrypted, o.user.username,
                 o.result_summary.get("payload_sha256", ""), o.result_summary.get("payload_bytes", ""),
                 o.error_code, o.started_at, o.finished_at]
                for o in qs.iterator(chunk_size=500))
        return csv_response("operations", ["created_at", "id", "kind", "status", "algorithm", "encrypted",
                                           "user", "payload_sha256", "payload_bytes", "error_code",
                                           "started_at", "finished_at"], rows, total)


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
