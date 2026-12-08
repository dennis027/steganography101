"""Cases, evidence, chain of custody and findings (Phase 10, database design §2.6)."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone


class Counter(models.Model):
    """Gap-free yearly sequences for human-readable numbers (CASE-2026-0001, EV-2026-000042)."""

    name = models.CharField(max_length=16)
    year = models.PositiveSmallIntegerField()
    value = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["name", "year"], name="uniq_counter_year")]

    def __str__(self) -> str:
        return f"{self.name}-{self.year}:{self.value}"

    @classmethod
    def next(cls, name: str, width: int) -> str:
        year = timezone.now().year
        with transaction.atomic():
            cls.objects.get_or_create(name=name, year=year)
            c = cls.objects.select_for_update().get(name=name, year=year)
            c.value += 1
            c.save(update_fields=["value"])
        return f"{name}-{year}-{c.value:0{width}d}"


class CaseStatus(models.TextChoices):
    OPEN = "OPEN"
    ON_HOLD = "ON_HOLD"
    CLOSED = "CLOSED"


class Case(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case_number = models.CharField(max_length=20, unique=True)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, max_length=5000)
    status = models.CharField(max_length=8, choices=CaseStatus.choices, default=CaseStatus.OPEN,
                              db_index=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.case_number


class CaseRole(models.TextChoices):
    LEAD = "LEAD"
    ANALYST = "ANALYST"
    VIEWER = "VIEWER"


class CaseMember(models.Model):
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                             related_name="case_memberships")
    role_in_case = models.CharField(max_length=8, choices=CaseRole.choices)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                 related_name="+")
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["case", "user"], name="uniq_case_member")]

    def __str__(self) -> str:
        return f"{self.user_id}:{self.role_in_case}"


class IntegrityStatus(models.TextChoices):
    VERIFIED = "VERIFIED"
    MISMATCH = "MISMATCH"
    UNVERIFIED = "UNVERIFIED"


class EvidenceItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    evidence_number = models.CharField(max_length=20, unique=True)
    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="evidence")
    stored_file = models.ForeignKey("media_store.StoredFile", on_delete=models.PROTECT,
                                    related_name="evidence_items")
    registered_sha256 = models.CharField(max_length=64)
    source_description = models.TextField(max_length=2000)
    acquired_at = models.DateTimeField(null=True, blank=True)
    registered_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                      related_name="+")
    registered_at = models.DateTimeField(auto_now_add=True)
    last_verified_at = models.DateTimeField(null=True, blank=True)
    integrity_status = models.CharField(max_length=10, choices=IntegrityStatus.choices,
                                        default=IntegrityStatus.VERIFIED)

    class Meta:
        ordering = ["registered_at"]

    def __str__(self) -> str:
        return self.evidence_number


class CustodyAction(models.TextChoices):
    REGISTERED = "REGISTERED"
    VIEWED = "VIEWED"
    DOWNLOADED = "DOWNLOADED"
    ANALYSED = "ANALYSED"
    VERIFIED = "VERIFIED"
    EXPORTED_IN_REPORT = "EXPORTED_IN_REPORT"


class CustodyEvent(models.Model):
    """Append-only (database trigger): the chain of custody of one evidence item."""

    id = models.BigAutoField(primary_key=True)
    evidence_item = models.ForeignKey(EvidenceItem, on_delete=models.PROTECT,
                                      related_name="custody")
    action = models.CharField(max_length=20, choices=CustodyAction.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    at = models.DateTimeField(default=timezone.now)
    sha256_at_event = models.CharField(max_length=64)
    operation = models.ForeignKey("operations.Operation", null=True, blank=True,
                                  on_delete=models.PROTECT, related_name="+")
    report = models.ForeignKey("reports.Report", null=True, blank=True, on_delete=models.PROTECT,
                               related_name="+")
    notes = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["at", "id"]

    def __str__(self) -> str:
        return f"{self.action}@{self.at:%Y-%m-%dT%H:%M:%S}"


class FindingKind(models.TextChoices):
    OBSERVED_FACT = "OBSERVED_FACT"
    ANALYST_INTERPRETATION = "ANALYST_INTERPRETATION"
    AUTOMATED_RESULT = "AUTOMATED_RESULT"


class Finding(models.Model):
    """Never edited in place: a correction is a new row, linked from the old one."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.PROTECT, related_name="findings")
    evidence_item = models.ForeignKey(EvidenceItem, null=True, blank=True,
                                      on_delete=models.PROTECT, related_name="findings")
    kind = models.CharField(max_length=24, choices=FindingKind.choices)
    text = models.TextField(max_length=5000)
    operation = models.ForeignKey("operations.Operation", null=True, blank=True,
                                  on_delete=models.PROTECT, related_name="+")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                               related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    superseded_by = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT,
                                         related_name="supersedes")

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"{self.kind}:{self.id}"


class TaskStatus(models.TextChoices):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"


class TaskPriority(models.TextChoices):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"


class CaseTask(models.Model):
    """A unit of work on a case, optionally about one evidence item, assigned to a member."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=200)
    details = models.TextField(max_length=2000, blank=True)
    status = models.CharField(max_length=12, choices=TaskStatus.choices, default=TaskStatus.OPEN,
                              db_index=True)
    priority = models.CharField(max_length=8, choices=TaskPriority.choices,
                                default=TaskPriority.NORMAL)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="case_tasks")
    evidence_item = models.ForeignKey(EvidenceItem, null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name="tasks")
    due_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["status", "due_date", "-created_at"]
        indexes = [models.Index(fields=["assignee", "status"])]

    def __str__(self) -> str:
        return self.title


class CaseComment(models.Model):
    """Case discussion. Append-only like findings: a comment is never edited or deleted."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                               related_name="+")
    body = models.TextField(max_length=4000)
    mentions = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"comment:{self.id}"
