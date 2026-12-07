"""Stored files: immutable, content-addressed blobs plus per-use provenance rows."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class MediaKind(models.TextChoices):
    IMAGE = "IMAGE"
    AUDIO = "AUDIO"
    VIDEO = "VIDEO"
    DOCUMENT = "DOCUMENT"
    ARCHIVE = "ARCHIVE"
    TEXT = "TEXT"
    OTHER = "OTHER"


class FileRole(models.TextChoices):
    ORIGINAL_UPLOAD = "ORIGINAL_UPLOAD"
    STEGO_OUTPUT = "STEGO_OUTPUT"
    EXTRACTED_PAYLOAD = "EXTRACTED_PAYLOAD"
    ANALYSIS_ARTEFACT = "ANALYSIS_ARTEFACT"
    REPORT = "REPORT"
    SEALED_CONTAINER = "SEALED_CONTAINER"


class StoredFile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sha256 = models.CharField(max_length=64, db_index=True)
    md5 = models.CharField(max_length=32)
    size_bytes = models.BigIntegerField()
    detected_mime = models.CharField(max_length=120)
    client_filename = models.CharField(max_length=255, blank=True)
    media_kind = models.CharField(max_length=10, choices=MediaKind.choices)
    media_props = models.JSONField(default=dict, blank=True)
    role = models.CharField(max_length=20, choices=FileRole.choices)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT,
                               related_name="derivatives")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    retention_until = models.DateTimeField(null=True, blank=True)
    # Set when the retention sweeper removed this file's bytes (the row stays as provenance).
    purged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.role}:{self.sha256[:12]}"
