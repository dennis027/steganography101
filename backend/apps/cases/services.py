"""Case and evidence rules: membership scoping, registration, custody, verification.

Authorisation (API design §2.8):
* Investigators create cases (and become LEAD) and see only cases they are members of.
* Auditors and admins can read every case; only admins (or the case LEAD) manage members.
* LEAD and ANALYST members write (evidence, findings, analyses, reports); VIEWER is read-only.
* Nothing here deletes evidence, custody events or findings.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.accounts.models import Role
from apps.audit import services as audit
from apps.common.errors import ApiProblem
from apps.media_store import services as media_svc
from apps.media_store import storage
from apps.media_store.models import FileRole

from .models import (
    Case,
    CaseMember,
    CaseRole,
    CaseStatus,
    Counter,
    CustodyAction,
    CustodyEvent,
    EvidenceItem,
    IntegrityStatus,
)

WRITE_ROLES = (CaseRole.LEAD, CaseRole.ANALYST)


def visible_cases(user: Any) -> QuerySet[Case]:
    if user.has_role(Role.ADMIN, Role.AUDITOR):
        return Case.objects.all()
    if user.has_role(Role.INVESTIGATOR):
        return Case.objects.filter(members__user=user)
    return Case.objects.none()


def get_case(user: Any, case_id: Any) -> Case:
    return get_object_or_404(visible_cases(user), pk=case_id)


def role_in(case: Case, user: Any) -> str | None:
    m = CaseMember.objects.filter(case=case, user=user).only("role_in_case").first()
    return m.role_in_case if m else None


def require_write(case: Case, user: Any) -> None:
    """Members with LEAD/ANALYST on a non-closed case."""
    if role_in(case, user) not in WRITE_ROLES or not user.has_role(Role.INVESTIGATOR):
        raise ApiProblem("FORBIDDEN", "You cannot change this case",
                         "Only the case lead and analysts can add to a case.", 403)
    if case.status == CaseStatus.CLOSED:
        raise ApiProblem("CASE_CLOSED", "This case is closed",
                         "Reopen the case to add evidence, findings or reports.", 409)


def require_manage(case: Case, user: Any) -> None:
    if not (user.has_role(Role.ADMIN) or role_in(case, user) == CaseRole.LEAD):
        raise ApiProblem("FORBIDDEN", "Only the case lead or an administrator can do this",
                         http_status=403)


def create_case(request: Any, title: str, description: str) -> Case:
    user = request.user
    with transaction.atomic():
        case = Case.objects.create(case_number=Counter.next("CASE", 4), title=title,
                                   description=description, created_by=user)
        CaseMember.objects.create(case=case, user=user, role_in_case=CaseRole.LEAD, added_by=user)
    audit.record("case.create", request=request, object_type="case", object_id=case.id,
                 details={"case_number": case.case_number})
    return case


def set_status(request: Any, case: Case, status: str) -> Case:
    require_manage(case, request.user)
    if case.status != status:
        case.status = status
        case.closed_at = timezone.now() if status == CaseStatus.CLOSED else None
        case.save(update_fields=["status", "closed_at"])
        audit.record("case.status", request=request, object_type="case", object_id=case.id,
                     details={"case_number": case.case_number, "status": status})
    return case


def custody(item: EvidenceItem, action: str, actor: Any, *, sha256: str | None = None,
            operation: Any = None, report: Any = None, notes: str = "") -> CustodyEvent:
    return CustodyEvent.objects.create(evidence_item=item, action=action, actor=actor,
                                       sha256_at_event=sha256 or item.registered_sha256,
                                       operation=operation, report=report, notes=notes[:500])


def register_evidence(request: Any, case: Case, data: bytes, filename: str, source: str,
                      acquired_at: Any) -> EvidenceItem:
    require_write(case, request.user)
    user = request.user
    with transaction.atomic():
        f = media_svc.store(data, role=FileRole.ORIGINAL_UPLOAD, user=user,
                            client_filename=filename)
        item = EvidenceItem.objects.create(
            evidence_number=Counter.next("EV", 6), case=case, stored_file=f,
            registered_sha256=f.sha256, source_description=source, acquired_at=acquired_at,
            registered_by=user, last_verified_at=timezone.now())
        custody(item, CustodyAction.REGISTERED, user,
                notes=f"Registered {f.size_bytes} bytes ({f.detected_mime}); SHA-256 recorded")
    audit.record("evidence.register", request=request, object_type="evidence",
                 object_id=item.id, details={"evidence_number": item.evidence_number,
                                             "case_number": case.case_number,
                                             "sha256": f.sha256, "filename": f.client_filename})
    from apps.hashsets.services import match_evidence

    match_evidence(item)
    return item


def get_evidence(user: Any, evidence_id: Any) -> EvidenceItem:
    return get_object_or_404(
        EvidenceItem.objects.select_related("case", "stored_file", "registered_by")
        .prefetch_related("hash_matches__hashset").filter(case__in=visible_cases(user)), pk=evidence_id)


def evidence_bytes(item: EvidenceItem) -> bytes:
    """Read the original and check it against the registered hash (never a silent mismatch)."""
    try:
        data = storage.read_bytes(item.stored_file.sha256, verify=True)
    except storage.IntegrityError:
        data = None
    if data is None or item.stored_file.sha256 != item.registered_sha256:
        raise ApiProblem("INTEGRITY_MISMATCH", "Evidence failed integrity verification",
                         "The stored original no longer matches its registered SHA-256.", 409)
    return data


def verify(request: Any, item: EvidenceItem) -> EvidenceItem:
    import hashlib

    try:
        data = storage.read_bytes(item.stored_file.sha256, verify=False)
        actual = hashlib.sha256(data).hexdigest()
    except storage.IntegrityError:  # blob missing
        actual = ""
    ok = actual == item.registered_sha256
    item.integrity_status = IntegrityStatus.VERIFIED if ok else IntegrityStatus.MISMATCH
    item.last_verified_at = timezone.now()
    item.save(update_fields=["integrity_status", "last_verified_at"])
    custody(item, CustodyAction.VERIFIED, request.user, sha256=actual or "0" * 64,
            notes="SHA-256 matches the registered value" if ok
            else "SHA-256 does NOT match the registered value")
    audit.record("evidence.verify", request=request, object_type="evidence", object_id=item.id,
                 outcome="SUCCESS" if ok else "FAILURE",
                 details={"evidence_number": item.evidence_number,
                          "integrity": item.integrity_status, "sha256": actual})
    return item
