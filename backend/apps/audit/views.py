from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any

from django.db.models import QuerySet
from django.http import StreamingHttpResponse
from rest_framework import generics
from rest_framework.pagination import CursorPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.csv_export import csv_response
from apps.common.permissions import IsAuditorOrAdmin

from . import services
from .models import AuditLogEntry
from .serializers import AuditLogEntrySerializer


class AuditPagination(CursorPagination):
    page_size = 50
    max_page_size = 200
    page_size_query_param = "page_size"
    ordering = "-seq"


class AuditListView(generics.ListAPIView):
    permission_classes = [IsAuditorOrAdmin]
    serializer_class = AuditLogEntrySerializer
    pagination_class = AuditPagination

    def get_queryset(self) -> QuerySet[AuditLogEntry]:
        return filter_audit(AuditLogEntry.objects.all(), self.request.query_params)


def filter_audit(qs: QuerySet[AuditLogEntry], p: Any) -> QuerySet[AuditLogEntry]:
    if p.get("actor"):
        qs = qs.filter(actor_label=p["actor"])
    if p.get("action"):
        qs = qs.filter(action__startswith=p["action"])
    if p.get("outcome"):
        qs = qs.filter(outcome=p["outcome"])
    if p.get("object_id"):
        qs = qs.filter(object_id=p["object_id"])
    if p.get("since"):
        qs = qs.filter(at__gte=p["since"])
    if p.get("until"):
        qs = qs.filter(at__lte=p["until"])
    return qs


class AuditExportView(APIView):
    """CSV of audit entries (oldest first), including both chain hashes for offline checking."""

    permission_classes = [IsAuditorOrAdmin]

    def get(self, request: Request) -> StreamingHttpResponse:
        qs = filter_audit(AuditLogEntry.objects.all(), request.query_params).order_by("seq")
        total = qs.count()
        services.record("export.csv", request=request, object_type="audit",
                        details={"kind": "audit", "count": total})
        rows = ([e.seq, e.at, e.actor_label, e.actor_ip, e.action, e.object_type, e.object_id, e.outcome,
                 json.dumps(e.details, sort_keys=True), e.request_id, e.prev_hash, e.entry_hash]
                for e in qs.iterator(chunk_size=1000))
        return csv_response("audit", ["seq", "at", "actor", "ip", "action", "object_type", "object_id",
                                      "outcome", "details", "request_id", "prev_hash", "entry_hash"],
                            rows, total)


class AuditVerifyView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request: Request) -> Response:
        result = services.verify_chain()
        services.record("audit.verify", request=request,
                        details={"status": "valid" if result.valid else "broken",
                                 "count": result.entries_checked})
        return Response(asdict(result))
