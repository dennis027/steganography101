"""In-app notifications: short, secret-free messages addressed to one user."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class NotificationLevel(models.TextChoices):
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    CRITICAL = "critical"


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="notifications")
    level = models.CharField(max_length=10, choices=NotificationLevel.choices,
                             default=NotificationLevel.INFO)
    category = models.CharField(max_length=32)
    title = models.CharField(max_length=160)
    body = models.CharField(max_length=500, blank=True)
    link = models.CharField(max_length=200, blank=True)
    # De-duplication key, e.g. "op:<uuid>" so a retried task notifies once.
    dedupe_key = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "read_at"])]
        constraints = [models.UniqueConstraint(fields=["user", "dedupe_key"],
                                               condition=~models.Q(dedupe_key=""),
                                               name="notification_dedupe")]

    def __str__(self) -> str:
        return f"{self.category}:{self.title}"
