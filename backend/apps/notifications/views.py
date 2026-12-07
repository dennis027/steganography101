from __future__ import annotations

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.auth import user_of

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "level", "category", "title", "body", "link", "created_at", "read_at"]


class NotificationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        qs = Notification.objects.filter(user=user_of(request))
        if request.query_params.get("unread") == "1":
            qs = qs.filter(read_at__isnull=True)
        return Response({"unread": Notification.objects.filter(user=user_of(request),
                                                               read_at__isnull=True).count(),
                         "results": NotificationSerializer(qs[:50], many=True).data})


class NotificationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request, pk: str) -> Response:
        n = get_object_or_404(Notification, pk=pk, user=user_of(request))
        if n.read_at is None:
            n.read_at = timezone.now()
            n.save(update_fields=["read_at"])
        return Response(NotificationSerializer(n).data)


class NotificationReadAllView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        count = Notification.objects.filter(user=user_of(request), read_at__isnull=True) \
            .update(read_at=timezone.now())
        return Response({"marked": count})
