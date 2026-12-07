"""Dashboard aggregates (database design §3): computed from rows on request, never from counters.

Scope follows object-level authorisation: operators and investigators see their own operations;
auditors and admins see the platform. Case figures cover the cases the user can see.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.db.models import Count, Q
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Role
from apps.common.auth import user_of

from .models import OperationKind, OperationStatus

WINDOW_DAYS = 30
SERIES_DAYS = 14
EMBED_KINDS = (OperationKind.EMBED, OperationKind.AUDIO_EMBED, OperationKind.VIDEO_EMBED)
ANALYSIS_KINDS = (OperationKind.ANALYZE_IMAGE, OperationKind.ANALYZE_AUDIO)


def _rows(qs: Any, key: str) -> list[dict[str, Any]]:
    return [{"key": r[key] or "unknown", "count": r["n"]} for r in qs]


class DashboardView(APIView):
    def get(self, request: Request) -> Response:
        from apps.cases.models import CaseStatus, Finding, IntegrityStatus
        from apps.cases.services import visible_cases
        from apps.reports.models import Report, ReportStatus

        from .views import visible_operations

        user = user_of(request)
        now = timezone.now()
        since = now - timedelta(days=WINDOW_DAYS)
        scoped = visible_operations(user).order_by()
        recent = scoped.filter(created_at__gte=since)
        failed = Q(status=OperationStatus.FAILED)

        start = (now - timedelta(days=SERIES_DAYS - 1)).date()
        by_day = {r["day"]: r for r in recent.filter(created_at__date__gte=start)
                  .annotate(day=TruncDate("created_at")).values("day")
                  .annotate(n=Count("id"), f=Count("id", filter=failed))}
        series = []
        for i in range(SERIES_DAYS):
            d = start + timedelta(days=i)
            r = by_day.get(d, {"n": 0, "f": 0})
            series.append({"date": d.isoformat(), "count": r["n"], "failed": r["f"]})

        body: dict[str, Any] = {
            "scope": "platform" if user.has_role(Role.ADMIN, Role.AUDITOR) else "own",
            "window_days": WINDOW_DAYS,
            "generated_at": now.isoformat(),
            "operations": {
                "total": scoped.count(),
                "window": recent.count(),
                "failed_window": recent.filter(failed).count(),
                "by_kind": [{"key": r["kind"], "count": r["n"], "failed": r["f"]} for r in
                            recent.values("kind").annotate(n=Count("id"), f=Count("id", filter=failed))
                            .order_by("-n")],
                "daily": series,
                "errors": _rows(recent.filter(failed).exclude(error_code="").values("error_code")
                                .annotate(n=Count("id")).order_by("-n")[:6], "error_code"),
                "algorithms": _rows(recent.filter(kind__in=EMBED_KINDS,
                                                  status=OperationStatus.SUCCEEDED)
                                    .values("algorithm_id").annotate(n=Count("id")).order_by("-n"),
                                    "algorithm_id"),
            },
            "analysis": {
                "verdicts": _rows(recent.filter(kind__in=ANALYSIS_KINDS,
                                                status=OperationStatus.SUCCEEDED)
                                  .annotate(v=KeyTextTransform("verdict", "result_summary"))
                                  .values("v").annotate(n=Count("id")).order_by("-n"), "v"),
                "ml_labels": _rows(recent.filter(kind=OperationKind.ML_CLASSIFY,
                                                 status=OperationStatus.SUCCEEDED)
                                   .annotate(v=KeyTextTransform("label", "result_summary"))
                                   .values("v").annotate(n=Count("id")).order_by("-n"), "v"),
            },
            "cases": None,
        }
        if user.has_role(Role.INVESTIGATOR, Role.AUDITOR, Role.ADMIN):
            cases = visible_cases(user).order_by()
            status = {r["status"]: r["n"] for r in cases.values("status").annotate(n=Count("id"))}
            from apps.cases.models import EvidenceItem

            evidence = EvidenceItem.objects.filter(case__in=cases)
            body["cases"] = {
                "open": status.get(CaseStatus.OPEN, 0),
                "on_hold": status.get(CaseStatus.ON_HOLD, 0),
                "closed": status.get(CaseStatus.CLOSED, 0),
                "evidence": evidence.count(),
                "integrity_mismatches": evidence.filter(
                    integrity_status=IntegrityStatus.MISMATCH).count(),
                "current_findings": Finding.objects.filter(case__in=cases,
                                                           superseded_by__isnull=True).count(),
                "reports": Report.objects.filter(case__in=cases,
                                                 status=ReportStatus.READY).count(),
            }
        return Response(body)
