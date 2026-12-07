"""Scheduled re-verification of every evidence original against its registered SHA-256.

A run always refreshes ``last_verified_at``. Custody gains an event only when the result
changes (or on every mismatch), so nightly checks do not bury the chain in routine entries;
the run itself is one audit entry. A mismatch notifies the case leads and administrators.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import asdict, dataclass, field
from typing import Any

from django.utils import timezone

from apps.accounts.models import Role, User
from apps.accounts.system import system_user
from apps.audit import services as audit
from apps.media_store import storage
from apps.notifications.models import NotificationLevel
from apps.notifications.services import notify_many

from .models import CaseRole, CustodyAction, EvidenceItem, IntegrityStatus
from .services import custody

log = logging.getLogger(__name__)


@dataclass
class IntegrityRun:
    checked: int = 0
    verified: int = 0
    mismatched: list[str] = field(default_factory=list)
    restored: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _actual_sha256(item: EvidenceItem) -> str:
    try:
        return hashlib.sha256(storage.read_bytes(item.stored_file.sha256, verify=False)).hexdigest()
    except storage.IntegrityError:  # blob missing
        return ""


def _alert(item: EvidenceItem, actual: str) -> None:
    leads = [m.user for m in item.case.members.select_related("user")
             .filter(role_in_case=CaseRole.LEAD, user__is_active=True)]
    admins = User.objects.filter(is_active=True, roles__role=Role.ADMIN).distinct()
    notify_many([*leads, *admins], f"Integrity mismatch: {item.evidence_number}",
                body=(f"Case {item.case.case_number}: the stored original no longer matches its "
                      "registered SHA-256" + ("" if actual else " (file missing)") + "."),
                link=f"/evidence/{item.id}", category="integrity",
                level=NotificationLevel.CRITICAL,
                dedupe_key=f"int:{item.id}:{(actual or 'missing')[:16]}")


def reverify_all() -> IntegrityRun:
    actor = system_user()
    run = IntegrityRun()
    items = EvidenceItem.objects.select_related("case", "stored_file").order_by("registered_at")
    for item in items.iterator(chunk_size=200):
        run.checked += 1
        actual = _actual_sha256(item)
        ok = actual == item.registered_sha256
        new = IntegrityStatus.VERIFIED if ok else IntegrityStatus.MISMATCH
        changed = new != item.integrity_status
        item.integrity_status, item.last_verified_at = new, timezone.now()
        item.save(update_fields=["integrity_status", "last_verified_at"])
        if ok:
            run.verified += 1
            if changed:
                run.restored.append(item.evidence_number)
                custody(item, CustodyAction.VERIFIED, actor, sha256=actual,
                        notes="Scheduled check: SHA-256 matches the registered value again")
        else:
            run.mismatched.append(item.evidence_number)
            custody(item, CustodyAction.VERIFIED, actor, sha256=actual or "0" * 64,
                    notes="Scheduled check: SHA-256 does NOT match the registered value")
            _alert(item, actual)
    audit.record("evidence.reverify", actor=actor,
                 outcome="FAILURE" if run.mismatched else "SUCCESS", object_type="evidence",
                 details={"count": run.checked, "mismatched": run.mismatched[:50]})
    if run.mismatched:
        log.warning("evidence integrity mismatches", extra={"count": len(run.mismatched)})
    return run
