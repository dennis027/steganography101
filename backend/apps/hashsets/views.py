"""Known-hash set endpoints.

Investigators, auditors and admins can read sets and look hashes up. Investigators and admins
create sets; only the creator or an admin changes or deletes one.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db.models import QuerySet
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import Role
from apps.audit import services as audit
from apps.common.auth import user_of
from apps.common.csv_export import csv_response
from apps.common.errors import ApiProblem
from apps.common.permissions import roles_required
from apps.media_store.services import read_upload

from . import services as svc
from .models import HashEntry, HashMatch, HashSet

Readers = roles_required(Role.INVESTIGATOR, Role.AUDITOR, Role.ADMIN)
Creators = roles_required(Role.INVESTIGATOR, Role.ADMIN)
MAX_LOOKUP = 1000


class HashSetSerializer(serializers.ModelSerializer):
    created_by = serializers.CharField(source="created_by.username", read_only=True)
    can_edit = serializers.SerializerMethodField()

    class Meta:
        model = HashSet
        fields = ["id", "name", "description", "category", "active", "entry_count", "created_by",
                  "created_at", "updated_at", "can_edit"]
        read_only_fields = ["id", "entry_count", "created_by", "created_at", "updated_at",
                            "can_edit"]

    def get_can_edit(self, obj: HashSet) -> bool:
        return _can_edit(self.context["request"].user, obj)

    def validate_name(self, v: str) -> str:
        v = v.strip()
        qs = HashSet.objects.filter(name__iexact=v)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A hash set with this name already exists.")
        return v


def _can_edit(user: Any, hs: HashSet) -> bool:
    return bool(user.has_role(Role.ADMIN) or (user.has_role(Role.INVESTIGATOR)
                                              and hs.created_by_id == user.pk))


def _editable(request: Request, hashset_id: str) -> HashSet:
    hs = get_object_or_404(HashSet, pk=hashset_id)
    if not _can_edit(request.user, hs):
        raise ApiProblem("FORBIDDEN", "Only the creator or an administrator can change this set",
                         http_status=403)
    return hs


class HashSetsView(APIView):
    def get_permissions(self) -> list[Any]:
        return [Creators()] if self.request.method == "POST" else [Readers()]

    def get(self, request: Request) -> Response:
        qs = HashSet.objects.select_related("created_by")
        return Response({"results": HashSetSerializer(qs, many=True,
                                                      context={"request": request}).data})

    def post(self, request: Request) -> Response:
        ser = HashSetSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        hs = ser.save(created_by=user_of(request))
        audit.record("hashset.create", request=request, object_type="hashset", object_id=hs.id,
                     details={"hashset": hs.name, "kind": hs.category})
        return Response(HashSetSerializer(hs, context={"request": request}).data,
                        status=status.HTTP_201_CREATED)


class HashSetDetailView(APIView):
    permission_classes = [Readers]

    def get(self, request: Request, hashset_id: str) -> Response:
        hs = get_object_or_404(HashSet.objects.select_related("created_by"), pk=hashset_id)
        return Response(HashSetSerializer(hs, context={"request": request}).data)

    def patch(self, request: Request, hashset_id: str) -> Response:
        hs = _editable(request, hashset_id)
        was_active = hs.active
        ser = HashSetSerializer(hs, data=request.data, partial=True, context={"request": request})
        ser.is_valid(raise_exception=True)
        hs = ser.save()
        audit.record("hashset.update", request=request, object_type="hashset", object_id=hs.id,
                     details={"hashset": hs.name, "fields": sorted(ser.validated_data)})
        if hs.active and not was_active:
            svc._dispatch_rescan(str(hs.id))
        return Response(HashSetSerializer(hs, context={"request": request}).data)

    def delete(self, request: Request, hashset_id: str) -> Response:
        hs = _editable(request, hashset_id)
        name, count = hs.name, hs.entry_count
        hs.delete()
        audit.record("hashset.delete", request=request, object_type="hashset",
                     object_id=hashset_id, details={"hashset": name, "count": count})
        return Response(status=status.HTTP_204_NO_CONTENT)


class ImportSerializer(serializers.Serializer):
    text = serializers.CharField(required=False, allow_blank=True, max_length=4 * 1024 * 1024,
                                 trim_whitespace=False)
    file = serializers.FileField(required=False)


class EntriesView(APIView):
    permission_classes = [Readers]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "batch"

    def get(self, request: Request, hashset_id: str) -> Response:
        hs = get_object_or_404(HashSet, pk=hashset_id)
        q = request.query_params.get("q", "").strip().lower()
        qs: QuerySet[HashEntry] = hs.entries.all()
        if q:
            qs = qs.filter(sha256__startswith=q) if all(c in "0123456789abcdef" for c in q) \
                else qs.filter(label__icontains=q)
        try:
            offset = max(int(request.query_params.get("offset", 0)), 0)
        except ValueError:
            offset = 0
        rows = list(qs.order_by("id")[offset:offset + 200])
        return Response({"count": qs.count(), "offset": offset, "results": [
            {"sha256": e.sha256, "label": e.label, "added_at": e.added_at} for e in rows]})

    def post(self, request: Request, hashset_id: str) -> Response:
        hs = _editable(request, hashset_id)
        ser = ImportSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        text = ser.validated_data.get("text") or ""
        up = ser.validated_data.get("file")
        if up is not None:
            raw = read_upload(up, settings.UMBRA_HASHSET_MAX_IMPORT_BYTES, "file")
            text = raw.decode("utf-8", errors="replace")
        if not text.strip():
            raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                             errors={"text": ["Paste hashes or choose a file."]})
        res = svc.import_entries(request, hs, text)
        hs.refresh_from_db()
        return Response({**res.as_dict(), "entry_count": hs.entry_count})


class EntryDetailView(APIView):
    permission_classes = [Readers]

    def delete(self, request: Request, hashset_id: str, sha256: str) -> Response:
        hs = _editable(request, hashset_id)
        deleted, _ = hs.entries.filter(sha256=sha256.lower()).delete()
        if not deleted:
            raise ApiProblem("NOT_FOUND", "Not in this hash set", http_status=404)
        HashSet.objects.filter(pk=hs.pk).update(entry_count=hs.entries.count())
        audit.record("hashset.entry.remove", request=request, object_type="hashset",
                     object_id=hs.id, details={"hashset": hs.name, "sha256": sha256.lower()})
        return Response(status=status.HTTP_204_NO_CONTENT)


class ExportView(APIView):
    permission_classes = [Readers]

    def get(self, request: Request, hashset_id: str) -> StreamingHttpResponse:
        hs = get_object_or_404(HashSet, pk=hashset_id)
        qs = hs.entries.order_by("id")
        total = qs.count()
        audit.record("export.csv", request=request, object_type="hashset", object_id=hs.id,
                     details={"kind": "hashset", "hashset": hs.name, "count": total})
        rows = ([e.sha256, e.label, e.added_at] for e in qs.iterator(chunk_size=5000))
        slug = "".join(c if c.isalnum() else "-" for c in hs.name.lower())[:40]
        return csv_response(f"hashset-{slug}", ["sha256", "label", "added_at"], rows, total)


class LookupSerializer(serializers.Serializer):
    sha256 = serializers.ListField(child=serializers.RegexField(r"^[0-9a-fA-F]{64}$"),
                                   min_length=1, max_length=MAX_LOOKUP)


class LookupView(APIView):
    permission_classes = [Readers]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "search"

    def post(self, request: Request) -> Response:
        ser = LookupSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        found = svc.lookup(ser.validated_data["sha256"])
        audit.record("hashset.lookup", request=request, object_type="hashset",
                     details={"count": len(ser.validated_data["sha256"]), "reason": f"{len(found)} hit(s)"})
        return Response({"matches": found})


class MatchesView(APIView):
    """Recent matches on evidence the caller can see."""

    permission_classes = [Readers]

    def get(self, request: Request) -> Response:
        from apps.cases.services import visible_cases

        qs = (HashMatch.objects.filter(evidence_item__case__in=visible_cases(request.user))
              .select_related("hashset", "evidence_item", "evidence_item__case")[:200])
        return Response({"results": [{
            "hashset_id": str(m.hashset_id), "hashset": m.hashset.name, "category": m.hashset.category,
            "label": m.label, "sha256": m.sha256, "matched_at": m.matched_at,
            "evidence_id": str(m.evidence_item_id), "evidence_number": m.evidence_item.evidence_number,
            "case_id": str(m.evidence_item.case_id), "case_number": m.evidence_item.case.case_number,
        } for m in qs]})
