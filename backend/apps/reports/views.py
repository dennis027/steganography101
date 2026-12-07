from __future__ import annotations

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Role
from apps.audit import services as audit
from apps.cases import services as case_svc
from apps.common.errors import ApiProblem
from apps.common.permissions import roles_required
from apps.media_store import storage
from apps.media_store.services import download_response

from . import services
from .models import Report

CaseReaders = roles_required(Role.INVESTIGATOR, Role.AUDITOR, Role.ADMIN)


class ReportSerializer(serializers.ModelSerializer):
    case_id = serializers.UUIDField(source="case.id", read_only=True)
    case_number = serializers.CharField(source="case.case_number", read_only=True)
    generated_by = serializers.CharField(source="generated_by.username", read_only=True)
    operation_id = serializers.UUIDField(source="operation.id", read_only=True)
    evidence_numbers = serializers.SerializerMethodField()

    class Meta:
        model = Report
        fields = ["id", "report_number", "case_id", "case_number", "template_version", "status",
                  "operation_id", "analyst_conclusion", "sha256_pdf", "sha256_json",
                  "audit_head_hash", "generated_by", "generated_at", "evidence_numbers"]
        read_only_fields = fields

    def get_evidence_numbers(self, obj: Report) -> list[str]:
        return [e.evidence_number for e in obj.included_evidence.order_by("registered_at")]


class ReportRequestSerializer(serializers.Serializer):
    evidence_ids = serializers.ListField(child=serializers.UUIDField(), required=False,
                                         allow_empty=True, max_length=500)
    analyst_conclusion = serializers.CharField(max_length=10000, required=False,
                                               allow_blank=True, default="")


class CaseReportsView(APIView):
    permission_classes = [CaseReaders]

    def get(self, request: Request, case_id: str) -> Response:
        case = case_svc.get_case(request.user, case_id)
        qs = case.reports.select_related("case", "generated_by", "operation")
        return Response({"results": ReportSerializer(qs, many=True).data})

    def post(self, request: Request, case_id: str) -> Response:
        case = case_svc.get_case(request.user, case_id)
        ser = ReportRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        rep = services.submit(request, case, ser.validated_data.get("evidence_ids"),
                              ser.validated_data["analyst_conclusion"])
        return Response(ReportSerializer(rep).data, status=status.HTTP_202_ACCEPTED)


def _get(request: Request, report_id: str) -> Report:
    return get_object_or_404(
        Report.objects.select_related("case", "generated_by", "operation", "pdf_file",
                                      "json_file")
        .filter(case__in=case_svc.visible_cases(request.user)), pk=report_id)


class ReportDetailView(APIView):
    permission_classes = [CaseReaders]

    def get(self, request: Request, report_id: str) -> Response:
        return Response(ReportSerializer(_get(request, report_id)).data)


class ReportDownloadView(APIView):
    """``?format=pdf|json`` (API design §2.8). DRF treats ``format`` as its renderer override and
    would 404 on ``pdf``; this view returns files, so renderer negotiation is forced."""

    permission_classes = [CaseReaders]

    def perform_content_negotiation(self, request, force=False):  # type: ignore[no-untyped-def]
        return super().perform_content_negotiation(request, force=True)

    def get(self, request: Request, report_id: str) -> HttpResponse:
        rep = _get(request, report_id)
        fmt = request.query_params.get("format", "pdf")
        if fmt not in ("pdf", "json"):
            raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                             errors={"format": ["Use pdf or json."]})
        f = rep.pdf_file if fmt == "pdf" else rep.json_file
        if f is None:
            raise ApiProblem("NOT_READY", "The report has not been generated yet",
                             http_status=409)
        try:
            resp = download_response(f)
        except storage.IntegrityError:
            raise ApiProblem("INTEGRITY_MISMATCH", "Report file failed integrity verification",
                             http_status=500) from None
        audit.record("report.download", request=request, object_type="report", object_id=rep.id,
                     details={"report_number": rep.report_number, "kind": fmt,
                              "sha256": f.sha256})
        return resp
