from __future__ import annotations

from django.db.models import QuerySet
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import Role
from apps.audit import services as audit
from apps.common.auth import user_of
from apps.common.errors import ApiProblem

from . import storage
from .models import StoredFile
from .serializers import StoredFileSerializer
from .services import download_response


def visible_files(user) -> QuerySet[StoredFile]:  # type: ignore[no-untyped-def]
    """Object-level scoping (threat #4): own files; auditors/admins see metadata of all."""
    qs = StoredFile.objects.all()
    if user.has_role(Role.ADMIN, Role.AUDITOR):
        return qs
    return qs.filter(created_by=user)


def _get(request: Request, file_id: str) -> StoredFile:
    f = get_object_or_404(visible_files(request.user), pk=file_id)
    return f


@api_view(["GET"])
def file_detail(request: Request, file_id: str) -> Response:
    return Response(StoredFileSerializer(_get(request, file_id)).data)


@api_view(["GET"])
def file_download(request: Request, file_id: str) -> HttpResponse:
    f = get_object_or_404(StoredFile.objects.filter(created_by=user_of(request)), pk=file_id)
    if f.retention_until and f.retention_until < timezone.now():
        raise ApiProblem("EXPIRED", "This file has expired", http_status=410)
    try:
        resp = download_response(f)
    except storage.IntegrityError:
        audit.record("file.download", request=request, outcome="FAILURE", object_type="file",
                     object_id=f.id, details={"reason": "integrity_mismatch"})
        raise ApiProblem("INTEGRITY_MISMATCH", "Stored file failed integrity verification",
                         http_status=500) from None
    audit.record("file.download", request=request, object_type="file", object_id=f.id,
                 details={"sha256": f.sha256, "role": f.role})
    return resp
