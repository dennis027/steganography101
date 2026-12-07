"""Generated case reports (database design §2.7). Rendered files are immutable StoredFiles."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class ReportStatus(models.TextChoices):
    QUEUED = "QUEUED"
    READY = "READY"
    FAILED = "FAILED"


class Report(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    report_number = models.CharField(max_length=20, unique=True)
    case = models.ForeignKey("cases.Case", on_delete=models.PROTECT, related_name="reports")
    template_version = models.CharField(max_length=16)
    status = models.CharField(max_length=8, choices=ReportStatus.choices,
                              default=ReportStatus.QUEUED)
    operation = models.OneToOneField("operations.Operation", on_delete=models.PROTECT,
                                     related_name="report")
    analyst_conclusion = models.TextField(max_length=10000, blank=True)
    included_evidence = models.ManyToManyField("cases.EvidenceItem", related_name="reports")
    pdf_file = models.ForeignKey("media_store.StoredFile", null=True, blank=True,
                                 on_delete=models.PROTECT, related_name="+")
    json_file = models.ForeignKey("media_store.StoredFile", null=True, blank=True,
                                  on_delete=models.PROTECT, related_name="+")
    sha256_pdf = models.CharField(max_length=64, blank=True)
    sha256_json = models.CharField(max_length=64, blank=True)
    audit_head_hash = models.CharField(max_length=64, blank=True)
    generated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                     related_name="+")
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-generated_at"]

    def __str__(self) -> str:
        return self.report_number
