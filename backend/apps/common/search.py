"""Global search across what the caller may already see: cases, evidence and operations.

Every query reuses the same visibility rules as the list endpoints, so search never reveals a
record the user could not open. Hash and id lookups need at least 8 hex characters.
"""

from __future__ import annotations

import contextlib
import re
import uuid
from typing import Any

from django.db.models import Q
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import Role

PER_GROUP = 6
HEX = re.compile(r"^[0-9a-f]{8,64}$")


def _cases(user: Any, q: str) -> list[dict[str, Any]]:
    from apps.cases.services import visible_cases

    qs = visible_cases(user).filter(Q(case_number__icontains=q) | Q(title__icontains=q)) \
        .order_by("-created_at")[:PER_GROUP]
    return [{"type": "case", "id": str(c.id), "title": f"{c.case_number} · {c.title}",
             "subtitle": c.status.title(), "link": f"/cases/{c.id}"} for c in qs]


def _evidence(user: Any, q: str, hexq: bool) -> list[dict[str, Any]]:
    from apps.cases.models import EvidenceItem
    from apps.cases.services import visible_cases

    cond = Q(evidence_number__icontains=q) | Q(stored_file__client_filename__icontains=q)
    if hexq:
        cond |= Q(registered_sha256__startswith=q)
    qs = (EvidenceItem.objects.select_related("case", "stored_file")
          .filter(case__in=visible_cases(user)).filter(cond).order_by("-registered_at")[:PER_GROUP])
    return [{"type": "evidence", "id": str(e.id),
             "title": f"{e.evidence_number} · {e.stored_file.client_filename or 'unnamed'}",
             "subtitle": f"{e.case.case_number} · SHA-256 {e.registered_sha256[:12]}…",
             "link": f"/evidence/{e.id}"} for e in qs]


def _operations(user: Any, q: str, hexq: bool) -> list[dict[str, Any]]:
    from apps.operations.views import visible_operations

    cond = Q(kind__iexact=q.replace(" ", "_")) | Q(algorithm_id__icontains=q)
    with contextlib.suppress(ValueError):
        cond |= Q(id=uuid.UUID(q))
    if hexq:
        cond |= (Q(id__startswith=q) | Q(result_summary__payload_sha256__startswith=q)
                 | Q(files__stored_file__sha256__startswith=q))
    qs = visible_operations(user).filter(cond).distinct().order_by("-created_at")[:PER_GROUP]
    return [{"type": "operation", "id": str(o.id), "title": f"{o.kind.replace('_', ' ').title()}"
             + (f" · {o.algorithm_id}" if o.algorithm_id else ""),
             "subtitle": f"{o.status.title()} · {o.created_at:%Y-%m-%d %H:%M}",
             "link": f"/operations/{o.id}"} for o in qs]


class SearchView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "search"

    def get(self, request: Request) -> Response:
        q = (request.query_params.get("q") or "").strip()[:100]
        if len(q) < 2:
            return Response({"query": q, "results": []})
        user = request.user
        hexq = bool(HEX.match(q.lower()))
        if hexq:
            q = q.lower()
        results: list[dict[str, Any]] = []
        if user.has_role(Role.INVESTIGATOR, Role.AUDITOR, Role.ADMIN):  # type: ignore[union-attr]
            results += _cases(user, q) + _evidence(user, q, hexq)
        results += _operations(user, q, hexq)
        return Response({"query": q, "results": results})
