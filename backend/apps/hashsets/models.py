"""Known-hash sets: lists of SHA-256 values that evidence and files are matched against.

Typical sets are known-bad (contraband, malware, previously seized stego tools), known-good
(operating-system files, to rule items out) and watch lists for a running investigation.
Only hashes and short labels are stored, never the files they describe.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class HashSetCategory(models.TextChoices):
    KNOWN_BAD = "KNOWN_BAD"
    KNOWN_GOOD = "KNOWN_GOOD"
    WATCH = "WATCH"


class HashSet(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80, unique=True)
    description = models.CharField(max_length=500, blank=True)
    category = models.CharField(max_length=10, choices=HashSetCategory.choices)
    active = models.BooleanField(default=True)
    entry_count = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class HashEntry(models.Model):
    id = models.BigAutoField(primary_key=True)
    hashset = models.ForeignKey(HashSet, on_delete=models.CASCADE, related_name="entries")
    sha256 = models.CharField(max_length=64, db_index=True)
    label = models.CharField(max_length=200, blank=True)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["hashset", "sha256"],
                                               name="uniq_hashset_entry")]

    def __str__(self) -> str:
        return self.sha256[:12]


class HashMatch(models.Model):
    """An evidence item whose registered SHA-256 appears in a hash set."""

    id = models.BigAutoField(primary_key=True)
    hashset = models.ForeignKey(HashSet, on_delete=models.CASCADE, related_name="matches")
    evidence_item = models.ForeignKey("cases.EvidenceItem", on_delete=models.CASCADE,
                                      related_name="hash_matches")
    sha256 = models.CharField(max_length=64)
    label = models.CharField(max_length=200, blank=True)
    matched_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-matched_at"]
        constraints = [models.UniqueConstraint(fields=["hashset", "evidence_item"],
                                               name="uniq_hashset_match")]

    def __str__(self) -> str:
        return f"{self.hashset_id}:{self.evidence_item_id}"
