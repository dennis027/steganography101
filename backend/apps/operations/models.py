"""Operation records: every embed/extract/analysis job, with secret-free parameters."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

FORBIDDEN_PARAM_KEYS = {"password", "passphrase", "key", "secret", "token"}


class OperationKind(models.TextChoices):
    CAPACITY = "CAPACITY"
    EMBED = "EMBED"
    EXTRACT = "EXTRACT"
    COMPARE = "COMPARE"
    BENCHMARK = "BENCHMARK"
    ROBUSTNESS_TEST = "ROBUSTNESS_TEST"
    ANALYZE_IMAGE = "ANALYZE_IMAGE"
    ANALYZE_AUDIO = "ANALYZE_AUDIO"
    ML_CLASSIFY = "ML_CLASSIFY"
    AUDIO_EMBED = "AUDIO_EMBED"
    AUDIO_EXTRACT = "AUDIO_EXTRACT"
    VIDEO_EMBED = "VIDEO_EMBED"
    VIDEO_EXTRACT = "VIDEO_EXTRACT"
    REPORT_RENDER = "REPORT_RENDER"
    TEXT_EMBED = "TEXT_EMBED"
    TEXT_EXTRACT = "TEXT_EXTRACT"
    BATCH_SCAN = "BATCH_SCAN"


class OperationStatus(models.TextChoices):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class Operation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=24, choices=OperationKind.choices, db_index=True)
    algorithm_id = models.CharField(max_length=64, blank=True)
    params = models.JSONField(default=dict, blank=True)
    encrypted = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=OperationStatus.choices,
                              default=OperationStatus.QUEUED, db_index=True)
    progress = models.PositiveSmallIntegerField(default=0)
    error_code = models.CharField(max_length=64, blank=True)
    error_message = models.CharField(max_length=300, blank=True)
    result_summary = models.JSONField(default=dict, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                             related_name="operations")
    celery_task_id = models.CharField(max_length=64, blank=True)
    # Set when the operation analysed a registered evidence item (Phase 10).
    evidence_item = models.ForeignKey("cases.EvidenceItem", null=True, blank=True,
                                      on_delete=models.PROTECT, related_name="operations")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"]),
                   models.Index(fields=["kind", "created_at"])]

    def __str__(self) -> str:
        return f"{self.kind}:{self.id}"

    def save(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        self.clean()
        super().save(*args, **kwargs)

    def clean(self) -> None:
        def walk(obj: object) -> None:
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if str(k).lower() in FORBIDDEN_PARAM_KEYS:
                        raise ValidationError("Secrets must never be stored in operation params")
                    walk(v)
            elif isinstance(obj, list):
                for v in obj:
                    walk(v)

        walk(self.params)
        walk(self.result_summary)

    @property
    def duration_ms(self) -> int | None:
        if self.started_at and self.finished_at:
            return int((self.finished_at - self.started_at).total_seconds() * 1000)
        return None


class FileUse(models.TextChoices):
    COVER = "COVER"
    PAYLOAD_SOURCE = "PAYLOAD_SOURCE"
    STEGO = "STEGO"
    SUSPECT = "SUSPECT"
    REFERENCE = "REFERENCE"
    EXTRACTED = "EXTRACTED"
    ARTEFACT = "ARTEFACT"


class OperationFile(models.Model):
    operation = models.ForeignKey(Operation, on_delete=models.CASCADE, related_name="files")
    stored_file = models.ForeignKey("media_store.StoredFile", on_delete=models.PROTECT,
                                    related_name="operation_uses")
    use = models.CharField(max_length=16, choices=FileUse.choices)
    name = models.CharField(max_length=64, blank=True)

    class Meta:
        indexes = [models.Index(fields=["operation", "use"])]

    def __str__(self) -> str:
        return f"{self.use}:{self.stored_file_id}"


class EmbedPreset(models.Model):
    """A user's saved embedding settings. Never holds a password or any payload."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="embed_presets")
    name = models.CharField(max_length=60)
    media = models.CharField(max_length=8)
    algorithm_id = models.CharField(max_length=64)
    profile = models.CharField(max_length=10, default="marked")
    encrypt = models.BooleanField(default=True)
    compress = models.BooleanField(default=True)
    ecc = models.CharField(max_length=8, default="none")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["user", "media", "name"], name="uniq_preset_name")]

    def __str__(self) -> str:
        return f"preset:{self.name}"
