"""Audit log writer and chain verifier."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from django.db import connection, transaction
from django.utils import timezone

from apps.common.logging import scrub
from apps.common.middleware import request_id_var

from .models import AuditLogEntry, Outcome

GENESIS = "0" * 64
_LOCK_KEY = 0x55_4D_42_52  # "UMBR"

# Only these detail keys are stored; everything else is dropped (secret-free by construction).
ALLOWED_DETAIL_KEYS = {
    "algorithm", "profile", "encrypted", "compressed", "content_type", "payload_bytes",
    "payload_sha256", "cover_sha256", "stego_sha256", "file_sha256", "sha256", "filename",
    "error_code", "reason", "kind", "role", "roles", "username", "status", "verdict",
    "evidence_number", "case_number", "report_number", "detectors", "model", "fields",
    "integrity", "method", "path", "operation_id", "count", "frames", "transformations",
    "algorithms", "media", "ecc", "container_version", "ecc_corrections", "mismatched", "hashset",
}


def _canonical(entry: AuditLogEntry) -> bytes:
    body = {
        "seq": entry.seq,
        "at": entry.at.isoformat(),
        "actor": str(entry.actor_id) if entry.actor_id else None,
        "actor_label": entry.actor_label,
        "actor_ip": entry.actor_ip,
        "action": entry.action,
        "object_type": entry.object_type,
        "object_id": entry.object_id,
        "outcome": entry.outcome,
        "details": entry.details,
        "prev_hash": entry.prev_hash,
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()


def compute_hash(entry: AuditLogEntry) -> str:
    return hashlib.sha256(_canonical(entry)).hexdigest()


def record(
    action: str,
    *,
    request: Any = None,
    actor: Any = None,
    outcome: str = Outcome.SUCCESS,
    object_type: str = "",
    object_id: Any = "",
    details: dict[str, Any] | None = None,
) -> AuditLogEntry:
    from apps.common.permissions import client_ip

    if actor is None and request is not None and getattr(request, "user", None) is not None:
        actor = request.user if request.user.is_authenticated else None
    clean = {k: v for k, v in (details or {}).items() if k in ALLOWED_DETAIL_KEYS}
    clean = scrub(clean)
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(%s)", [_LOCK_KEY])
        last = AuditLogEntry.objects.order_by("-seq").only("seq", "entry_hash").first()
        entry = AuditLogEntry(
            seq=(last.seq + 1) if last else 1,
            at=timezone.now(),
            actor=actor,
            actor_label=getattr(actor, "username", "") if actor else "",
            actor_ip=client_ip(request) if request is not None else None,
            user_agent=(request.META.get("HTTP_USER_AGENT", "")[:256] if request is not None
                        else ""),
            action=action,
            object_type=object_type,
            object_id=str(object_id) if object_id else "",
            outcome=outcome,
            details=clean,
            request_id=request_id_var.get(),
            prev_hash=last.entry_hash if last else GENESIS,
            entry_hash="",
        )
        entry.entry_hash = compute_hash(entry)
        entry.save(force_insert=True)
    return entry


@dataclass
class ChainVerification:
    valid: bool
    entries_checked: int
    head_hash: str
    first_broken_seq: int | None = None
    reason: str = ""


def verify_chain() -> ChainVerification:
    prev = GENESIS
    expected_seq = 1
    count = 0
    for entry in AuditLogEntry.objects.order_by("seq").iterator(chunk_size=2000):
        if entry.seq != expected_seq:
            return ChainVerification(False, count, prev, entry.seq, "Sequence gap (deleted entry)")
        if entry.prev_hash != prev:
            return ChainVerification(False, count, prev, entry.seq, "Broken link to previous entry")
        if compute_hash(entry) != entry.entry_hash:
            return ChainVerification(False, count, prev, entry.seq, "Entry content was modified")
        prev = entry.entry_hash
        expected_seq += 1
        count += 1
    return ChainVerification(True, count, prev)
