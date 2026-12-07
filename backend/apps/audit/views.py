from __future__ import annotations

from dataclasses import asdict

from django.db.models import QuerySet
from rest_framework import generics
from rest_framework.pagination import CursorPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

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
        qs = AuditLogEntry.objects.all()
        p = self.request.query_params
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


class AuditVerifyView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request: Request) -> Response:
        result = services.verify_chain()
        services.record("audit.verify", request=request,
                        details={"status": "valid" if result.valid else "broken",
                                 "count": result.entries_checked})
        return Response(asdict(result))
