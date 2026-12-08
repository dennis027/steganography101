"""Case, evidence, custody and finding endpoints (API design §2.8)."""

from __future__ import annotations

from django.conf import settings
from django.db import transaction
from django.db.models import Count
from django.http import HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import Role, User
from apps.audit import services as audit
from apps.common.auth import user_of
from apps.common.csv_export import csv_response
from apps.common.errors import ApiProblem
from apps.common.permissions import IsInvestigator, roles_required
from apps.media_store.services import download_response, read_upload
from apps.notifications.services import notify
from apps.operations.models import Operation
from apps.operations.serializers import OperationSerializer

from . import services as svc
from .models import CaseMember, CaseRole, CustodyAction, Finding
from .serializers import (
    AnalyzeEvidenceSerializer,
    CaseCreateSerializer,
    CaseSerializer,
    CaseStatusSerializer,
    CustodySerializer,
    EvidenceRegisterSerializer,
    EvidenceSerializer,
    FindingCreateSerializer,
    FindingSerializer,
    MemberAddSerializer,
    MemberSerializer,
)

CaseReaders = roles_required(Role.INVESTIGATOR, Role.AUDITOR, Role.ADMIN)


def _ops_summary(op: Operation) -> dict:
    s = op.result_summary or {}
    out = {"id": str(op.id), "kind": op.kind, "status": op.status,
           "created_at": op.created_at, "user": op.user.username, "error_code": op.error_code}
    if "verdict" in s:
        out["verdict"] = s["verdict"]
    if "probability" in s:
        out["probability"] = s["probability"]
        out["label"] = s.get("label")
    return out


class CasesView(APIView):
    def get_permissions(self):  # type: ignore[no-untyped-def]
        return [IsInvestigator()] if self.request.method == "POST" else [CaseReaders()]

    def get(self, request: Request) -> Response:
        qs = (svc.visible_cases(request.user).select_related("created_by")
              .prefetch_related("members").annotate(n_evidence=Count("evidence", distinct=True)))
        st = request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        return Response({"results": CaseSerializer(qs[:500], many=True,
                                                   context={"request": request}).data})

    def post(self, request: Request) -> Response:
        ser = CaseCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        case = svc.create_case(request, **ser.validated_data)
        return Response(CaseSerializer(case, context={"request": request}).data,
                        status=status.HTTP_201_CREATED)


class CaseDetailView(APIView):
    permission_classes = [CaseReaders]

    def get(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        data = CaseSerializer(case, context={"request": request}).data
        data["members"] = MemberSerializer(case.members.select_related("user", "added_by"),
                                           many=True).data
        return Response(data)

    def patch(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        ser = CaseStatusSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        svc.set_status(request, case, ser.validated_data["status"])
        return Response(CaseSerializer(case, context={"request": request}).data)


class MembersView(APIView):
    permission_classes = [CaseReaders]

    def get(self, request: Request, case_id: str) -> Response:
        """Members, plus (for those who can manage) the investigators who could be added."""
        case = svc.get_case(request.user, case_id)
        members = case.members.select_related("user", "added_by")
        body: dict = {"members": MemberSerializer(members, many=True).data}
        try:
            svc.require_manage(case, request.user)
            existing = {m.user_id for m in members}
            body["candidates"] = [
                {"username": u.username, "display_name": u.display_name}
                for u in User.objects.filter(roles__role=Role.INVESTIGATOR, is_active=True)
                .exclude(id__in=existing).order_by("username").distinct()]
        except ApiProblem:
            body["candidates"] = []
        return Response(body)

    def post(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        svc.require_manage(case, request.user)
        ser = MemberAddSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = User.objects.filter(username=ser.validated_data["username"], is_active=True).first()
        if user is None or not user.has_role(Role.INVESTIGATOR):
            raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                             errors={"username": ["Only active investigators can be case members."]})
        m, created = CaseMember.objects.update_or_create(
            case=case, user=user, defaults={"role_in_case": ser.validated_data["role_in_case"],
                                            "added_by": user_of(request)})
        audit.record("case.member.set", request=request, object_type="case", object_id=case.id,
                     details={"case_number": case.case_number, "username": user.username,
                              "role": m.role_in_case})
        if user.pk != request.user.pk:
            notify(user, f"Added to case {case.case_number}" if created
                   else f"Your role on {case.case_number} changed",
                   body=f"{case.title} · role: {m.role_in_case.title()}", link=f"/cases/{case.id}",
                   category="case")
        return Response(MemberSerializer(m).data,
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class MemberDetailView(APIView):
    permission_classes = [CaseReaders]

    def delete(self, request: Request, case_id: str, username: str) -> Response:
        case = svc.get_case(request.user, case_id)
        svc.require_manage(case, request.user)
        m = get_object_or_404(CaseMember, case=case, user__username=username)
        if m.role_in_case == CaseRole.LEAD and case.members.filter(
                role_in_case=CaseRole.LEAD).count() == 1:
            raise ApiProblem("LAST_LEAD", "A case must keep at least one lead", http_status=409)
        m.delete()
        audit.record("case.member.remove", request=request, object_type="case",
                     object_id=case.id,
                     details={"case_number": case.case_number, "username": username})
        return Response(status=status.HTTP_204_NO_CONTENT)


class EvidenceListView(APIView):
    permission_classes = [CaseReaders]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analysis"

    def get(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        qs = (case.evidence.select_related("case", "stored_file", "registered_by")
              .prefetch_related("hash_matches__hashset"))
        return Response({"results": EvidenceSerializer(qs, many=True).data})

    def post(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        svc.require_write(case, request.user)
        ser = EvidenceRegisterSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        upload = ser.validated_data["file"]
        data = read_upload(upload, settings.UMBRA_MAX_EVIDENCE_BYTES, "file")
        item = svc.register_evidence(request, case, data, getattr(upload, "name", "") or "",
                                     ser.validated_data["source_description"],
                                     ser.validated_data["acquired_at"])
        return Response(EvidenceSerializer(item).data, status=status.HTTP_201_CREATED)


class EvidenceExportView(APIView):
    """The case's evidence register as CSV: numbers, hashes, sources and integrity state."""

    permission_classes = [CaseReaders]

    def get(self, request: Request, case_id: str) -> StreamingHttpResponse:
        case = svc.get_case(request.user, case_id)
        qs = case.evidence.select_related("stored_file", "registered_by").order_by("registered_at")
        total = qs.count()
        audit.record("export.csv", request=request, object_type="case", object_id=case.id,
                     details={"kind": "evidence", "case_number": case.case_number, "count": total})
        rows = ([e.evidence_number, e.stored_file.client_filename, e.registered_sha256,
                 e.stored_file.size_bytes, e.stored_file.detected_mime, e.source_description,
                 e.acquired_at, e.registered_by.username, e.registered_at, e.integrity_status,
                 e.last_verified_at] for e in qs)
        return csv_response(f"{case.case_number}-evidence",
                            ["evidence_number", "filename", "sha256", "size_bytes", "mime", "source",
                             "acquired_at", "registered_by", "registered_at", "integrity",
                             "last_verified_at"], rows, total)


class EvidenceDetailView(APIView):
    permission_classes = [CaseReaders]

    def get(self, request: Request, evidence_id: str) -> Response:
        item = svc.get_evidence(request.user, evidence_id)
        data = EvidenceSerializer(item).data
        data["operations"] = [_ops_summary(o) for o in
                              item.operations.select_related("user").order_by("-created_at")]
        data["my_role"] = svc.role_in(item.case, request.user)
        data["case_status"] = item.case.status
        return Response(data)


class EvidenceVerifyView(APIView):
    permission_classes = [CaseReaders]

    def post(self, request: Request, evidence_id: str) -> Response:
        item = svc.get_evidence(request.user, evidence_id)
        if svc.role_in(item.case, request.user) is None and not user_of(request).has_role(
                Role.AUDITOR, Role.ADMIN):
            raise ApiProblem("FORBIDDEN", "Not a case member", http_status=403)
        return Response(EvidenceSerializer(svc.verify(request, item)).data)


class CustodyView(APIView):
    permission_classes = [CaseReaders]

    def get(self, request: Request, evidence_id: str) -> Response:
        item = svc.get_evidence(request.user, evidence_id)
        return Response({"results": CustodySerializer(
            item.custody.select_related("actor"), many=True).data})


class EvidenceDownloadView(APIView):
    """Members only (not auditors: they verify integrity, they do not take copies)."""

    permission_classes = [IsInvestigator]

    def get(self, request: Request, evidence_id: str) -> HttpResponse:
        item = svc.get_evidence(request.user, evidence_id)
        if svc.role_in(item.case, request.user) is None:
            raise ApiProblem("FORBIDDEN", "Not a case member", http_status=403)
        svc.evidence_bytes(item)  # raises on mismatch before anything is served
        resp = download_response(item.stored_file)
        svc.custody(item, CustodyAction.DOWNLOADED, request.user,
                    notes="Original downloaded (hash verified before serving)")
        audit.record("evidence.download", request=request, object_type="evidence",
                     object_id=item.id, details={"evidence_number": item.evidence_number,
                                                 "sha256": item.registered_sha256})
        return resp


class EvidenceAnalyzeView(APIView):
    permission_classes = [IsInvestigator]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analysis"

    def post(self, request: Request, evidence_id: str) -> Response:
        item = svc.get_evidence(request.user, evidence_id)
        svc.require_write(item.case, request.user)
        ser = AnalyzeEvidenceSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        kind = item.stored_file.media_kind
        method = ser.validated_data["method"]
        if kind not in ("IMAGE", "AUDIO") or (method == "ml" and kind != "IMAGE"):
            raise ApiProblem("UNSUPPORTED_MEDIA", "This analysis does not apply to this evidence",
                             "Statistical analysis supports images and WAV audio; the ML model "
                             f"supports images only. This item is {kind.lower()}.", 415)
        data = svc.evidence_bytes(item)
        if method == "ml":
            from apps.ml_registry import services as ml_svc
            from umbra.ml.model import DEFAULT_MODEL

            op = ml_svc.submit(request, data, "", DEFAULT_MODEL, evidence=item)
        else:
            from apps.analysis import services as an_svc

            media = "audio" if item.stored_file.media_kind == "AUDIO" else "image"
            op = an_svc.submit(request, data, "", media, evidence=item)
        op.refresh_from_db()
        return Response(OperationSerializer(op).data, status=status.HTTP_202_ACCEPTED)


class CaseOperationsView(APIView):
    """Analyses of this case's evidence (any member's), newest first: what findings can cite."""

    permission_classes = [CaseReaders]

    def get(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        ops = (Operation.objects.filter(evidence_item__case=case)
               .select_related("user", "evidence_item").order_by("-created_at")[:500])
        return Response({"results": [
            {**_ops_summary(o), "evidence_id": str(o.evidence_item_id),
             "evidence_number": o.evidence_item.evidence_number if o.evidence_item else None}
            for o in ops]})


class FindingsView(APIView):
    permission_classes = [CaseReaders]

    def get(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        qs = (case.findings.select_related("author", "evidence_item", "supersedes")
              .order_by("created_at"))
        return Response({"results": FindingSerializer(qs, many=True).data})

    def post(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        svc.require_write(case, request.user)
        ser = FindingCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        item = None
        if v["evidence_id"]:
            item = case.evidence.filter(pk=v["evidence_id"]).first()
            if item is None:
                raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                                 errors={"evidence_id": ["Not evidence in this case."]})
        op = None
        if v["operation_id"]:
            op = Operation.objects.filter(pk=v["operation_id"], evidence_item__case=case).first()
            if op is None:
                raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                                 errors={"operation_id": [
                                     "Only analyses of this case's evidence can be cited."]})
            item = item or op.evidence_item
        with transaction.atomic():
            prev = None
            if v["supersedes"]:
                prev = (Finding.objects.select_for_update()
                        .filter(pk=v["supersedes"], case=case).first())
                if prev is None or prev.superseded_by_id:
                    raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                                     errors={"supersedes": [
                                         "Only a current finding of this case can be corrected."]})
            f = Finding.objects.create(case=case, evidence_item=item, kind=v["kind"],
                                       text=v["text"], operation=op, author=user_of(request))
            if prev is not None:
                Finding.objects.filter(pk=prev.pk).update(superseded_by=f)
        audit.record("finding.create", request=request, object_type="finding", object_id=f.id,
                     details={"case_number": case.case_number, "kind": f.kind,
                              "operation_id": str(op.id) if op else None,
                              "reason": "correction" if prev else None})
        return Response(FindingSerializer(f).data, status=status.HTTP_201_CREATED)


