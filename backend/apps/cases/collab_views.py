"""Endpoints for case tasks, discussion and the activity timeline."""

from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Role
from apps.common.auth import user_of
from apps.common.permissions import roles_required

from . import collab
from . import services as svc
from .models import CaseComment, CaseTask, TaskPriority, TaskStatus

CaseReaders = roles_required(Role.INVESTIGATOR, Role.AUDITOR, Role.ADMIN)


def _user(u: Any) -> dict[str, Any] | None:
    return {"username": u.username, "display_name": u.display_name} if u else None


class TaskSerializer(serializers.ModelSerializer):
    assignee = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()
    completed_by = serializers.SerializerMethodField()
    evidence = serializers.SerializerMethodField()
    case_id = serializers.UUIDField(source="case.id", read_only=True)
    case_number = serializers.CharField(source="case.case_number", read_only=True)

    class Meta:
        model = CaseTask
        fields = ["id", "case_id", "case_number", "title", "details", "status", "priority",
                  "assignee", "evidence", "due_date", "created_by", "created_at", "updated_at",
                  "completed_at", "completed_by"]

    def get_assignee(self, o: CaseTask) -> dict[str, Any] | None:
        return _user(o.assignee)

    def get_created_by(self, o: CaseTask) -> dict[str, Any] | None:
        return _user(o.created_by)

    def get_completed_by(self, o: CaseTask) -> dict[str, Any] | None:
        return _user(o.completed_by)

    def get_evidence(self, o: CaseTask) -> dict[str, Any] | None:
        e = o.evidence_item
        return {"id": str(e.id), "evidence_number": e.evidence_number} if e else None


class TaskWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    details = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    priority = serializers.ChoiceField(choices=TaskPriority.choices, required=False)
    status = serializers.ChoiceField(choices=TaskStatus.choices, required=False)
    assignee = serializers.CharField(max_length=150, required=False, allow_blank=True,
                                     allow_null=True)
    evidence_id = serializers.UUIDField(required=False, allow_null=True)
    due_date = serializers.DateField(required=False, allow_null=True)


def _task_qs() -> QuerySet[CaseTask]:
    return CaseTask.objects.select_related("case", "assignee", "created_by", "completed_by",
                                           "evidence_item")


class CaseTasksView(APIView):
    permission_classes = [CaseReaders]

    def get(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        return Response({"results": TaskSerializer(_task_qs().filter(case=case), many=True).data})

    def post(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        ser = TaskWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        task = collab.create_task(request, case, ser.validated_data)
        return Response(TaskSerializer(_task_qs().get(pk=task.pk)).data,
                        status=status.HTTP_201_CREATED)


class TaskDetailView(APIView):
    permission_classes = [CaseReaders]

    def _get(self, request: Request, task_id: str) -> CaseTask:
        return get_object_or_404(_task_qs().filter(case__in=svc.visible_cases(request.user)),
                                 pk=task_id)

    def patch(self, request: Request, task_id: str) -> Response:
        task = self._get(request, task_id)
        ser = TaskWriteSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        collab.update_task(request, task, ser.validated_data)
        return Response(TaskSerializer(_task_qs().get(pk=task.pk)).data)

    def delete(self, request: Request, task_id: str) -> Response:
        collab.delete_task(request, self._get(request, task_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyTasksView(APIView):
    """Open tasks assigned to the caller, across their cases (dashboard widget)."""

    def get(self, request: Request) -> Response:
        user = user_of(request)
        qs = (_task_qs().filter(assignee=user, case__in=svc.visible_cases(user))
              .exclude(status=TaskStatus.DONE).order_by("due_date", "-priority", "created_at")[:50])
        return Response({"results": TaskSerializer(qs, many=True).data})


class CommentSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    mentions = serializers.SerializerMethodField()

    class Meta:
        model = CaseComment
        fields = ["id", "author", "body", "mentions", "created_at"]

    def get_author(self, o: CaseComment) -> dict[str, Any] | None:
        return _user(o.author)

    def get_mentions(self, o: CaseComment) -> list[str]:
        return sorted(u.username for u in o.mentions.all())


class CommentWriteSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=4000)


class CaseCommentsView(APIView):
    permission_classes = [CaseReaders]

    def get(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        qs = case.comments.select_related("author").prefetch_related("mentions")
        members = [{"username": m.user.username, "display_name": m.user.display_name}
                   for m in case.members.select_related("user").order_by("user__username")]
        return Response({"results": CommentSerializer(qs, many=True).data, "members": members,
                         "can_post": svc.role_in(case, request.user) is not None})

    def post(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        ser = CommentWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        c = collab.post_comment(request, case, ser.validated_data["body"])
        return Response(CommentSerializer(c).data, status=status.HTTP_201_CREATED)


class CaseTimelineView(APIView):
    permission_classes = [CaseReaders]

    def get(self, request: Request, case_id: str) -> Response:
        case = svc.get_case(request.user, case_id)
        raw = request.query_params.get("kinds", "")
        kinds = {k for k in raw.split(",") if k in collab.TIMELINE_KINDS} or None
        return Response({"results": collab.timeline(case, kinds), "kinds": collab.TIMELINE_KINDS})


class CaseBundleView(APIView):
    """ZIP of the whole case record. ``?originals=1`` adds evidence originals (members only)."""

    permission_classes = [CaseReaders]

    def get(self, request: Request, case_id: str) -> FileResponse:
        from apps.audit import services as audit

        from .bundle import build

        case = svc.get_case(request.user, case_id)
        originals = request.query_params.get("originals") in ("1", "true")
        fh, summary = build(request, case, originals)
        audit.record("case.bundle", request=request, object_type="case", object_id=case.id,
                     details={"case_number": case.case_number, "count": summary["originals"],
                              "reason": "with originals" if originals else "records only"})
        resp = FileResponse(fh, as_attachment=True,
                            filename=f"{case.case_number}-bundle.zip",
                            content_type="application/zip")
        resp["Cache-Control"] = "private, no-store"
        resp["X-Umbra-Originals"] = str(summary["originals"])
        resp["Access-Control-Expose-Headers"] = "X-Umbra-Originals"
        return resp
