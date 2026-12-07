"""Case report generation (Phase 10).

A report is two immutable files generated from one snapshot:

* **JSON** (``umbra.case-report`` v1): the machine-readable record. Everything in it comes from
  stored rows; nothing is recomputed or estimated at render time except the integrity re-check of
  each evidence item, which is the point of the report.
* **PDF**, rendered from the same snapshot with WeasyPrint. It prints the SHA-256 of the JSON
  file and the audit-chain head hash, so a reader can tie the paper copy to the digital record
  and anchor the audit log externally (database design §2.8, control 4).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from apps.audit import services as audit
from apps.cases.models import (
    Case,
    Counter,
    CustodyAction,
    EvidenceItem,
    IntegrityStatus,
)
from apps.cases.services import custody, require_write
from apps.common.errors import ApiProblem
from apps.media_store import services as media_svc
from apps.media_store import storage
from apps.media_store.models import FileRole
from apps.operations.models import Operation, OperationKind, OperationStatus

from .models import Report, ReportStatus

TEMPLATE_VERSION = "1"
FORMAT = "umbra.case-report"

INTERPRETATION = [
    "Statistical and machine-learning results express how strongly the data matches known "
    "embedding patterns. They are evidence of likelihood, not proof that a message exists.",
    "\"No evidence\" does not mean a file is clean: low embedding rates and adaptive or "
    "transform-domain methods can evade every detector used here.",
    "Machine-learning scores were calibrated on synthetic images; see the model card for the "
    "measured false-positive and detection rates.",
    "Findings are recorded as observed facts, analyst interpretations or automated results, and "
    "are never edited in place: corrections are listed with the finding they replace.",
]


def _user(u: Any) -> dict[str, str] | None:
    return {"username": u.username, "display_name": u.display_name} if u else None


def _iso(dt: Any) -> str | None:
    return dt.isoformat() if dt else None


def submit(request: Any, case: Case, evidence_ids: list[Any] | None,
           conclusion: str) -> Report:
    from .tasks import render_report

    require_write(case, request.user)
    items = list(case.evidence.all() if not evidence_ids
                 else case.evidence.filter(pk__in=evidence_ids))
    if evidence_ids and len(items) != len(set(evidence_ids)):
        raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                         errors={"evidence_ids": ["Only evidence of this case can be included."]})
    with transaction.atomic():
        op = Operation.objects.create(kind=OperationKind.REPORT_RENDER, user=request.user,
                                      params={"case_number": case.case_number,
                                              "count": len(items)})
        rep = Report.objects.create(report_number=Counter.next("RPT", 4), case=case,
                                    template_version=TEMPLATE_VERSION, operation=op,
                                    analyst_conclusion=conclusion, generated_by=request.user)
        rep.included_evidence.set(items)
        op_id = str(op.id)

        def dispatch() -> None:
            res = render_report.delay(op_id)
            Operation.objects.filter(pk=op_id).update(celery_task_id=res.id or "")

        transaction.on_commit(dispatch)
    audit.record("report.submit", request=request, object_type="report", object_id=rep.id,
                 details={"report_number": rep.report_number, "case_number": case.case_number,
                          "count": len(items)})
    return rep


def _analysis(op: Operation) -> dict[str, Any]:
    s = op.result_summary or {}
    out: dict[str, Any] = {
        "operation_id": str(op.id), "kind": op.kind, "status": op.status,
        "performed_by": op.user.username, "started_at": _iso(op.started_at),
        "finished_at": _iso(op.finished_at),
        "evidence_number": op.evidence_item.evidence_number if op.evidence_item else None,
        "error_code": op.error_code or None,
    }
    if op.kind in (OperationKind.ANALYZE_IMAGE, OperationKind.ANALYZE_AUDIO) and s:
        ov = s.get("overall", {})
        out["statistical"] = {
            "verdict": s.get("verdict"), "estimated_rate": s.get("estimated_rate"),
            "reasons": s.get("reasons", []), "signature": bool(s.get("signature")),
            "chi_square_p": (ov.get("chi_square") or {}).get("p_value"),
            "rs_rate": (ov.get("rs") or {}).get("rate"),
            "spa_rate": (ov.get("spa") or {}).get("rate"),
            "warnings": s.get("warnings", []),
        }
    if op.kind == OperationKind.ML_CLASSIFY and s:
        out["ml"] = {k: s.get(k) for k in ("model_id", "model_sha256", "probability",
                                           "threshold", "label", "warnings")}
    return out


def _finding(f: Any) -> dict[str, Any]:
    return {"id": str(f.id), "kind": f.kind, "text": f.text, "author": f.author.username,
            "created_at": _iso(f.created_at),
            "evidence_number": f.evidence_item.evidence_number if f.evidence_item else None,
            "operation_id": str(f.operation_id) if f.operation_id else None,
            "superseded_by": str(f.superseded_by_id) if f.superseded_by_id else None}


def build_snapshot(rep: Report) -> tuple[dict[str, Any], list[tuple[EvidenceItem, str]]]:
    """Collect everything the report states. Returns (document, [(item, sha256 now)])."""
    case = rep.case
    items = list(rep.included_evidence.select_related("stored_file", "registered_by")
                 .order_by("registered_at"))
    checked: list[tuple[EvidenceItem, str]] = []
    evidence = []
    for it in items:
        try:
            now = hashlib.sha256(storage.read_bytes(it.stored_file.sha256, verify=False)).hexdigest()
        except storage.IntegrityError:  # blob missing
            now = ""
        checked.append((it, now))
        f = it.stored_file
        evidence.append({
            "evidence_number": it.evidence_number, "filename": f.client_filename,
            "size_bytes": f.size_bytes, "detected_mime": f.detected_mime, "md5": f.md5,
            "registered_sha256": it.registered_sha256, "sha256_at_report": now,
            "integrity": "VERIFIED" if now == it.registered_sha256 else "MISMATCH",
            "source_description": it.source_description, "acquired_at": _iso(it.acquired_at),
            "registered_by": it.registered_by.username, "registered_at": _iso(it.registered_at),
            "custody": [{"action": e.action, "actor": e.actor.username, "at": _iso(e.at),
                         "sha256": e.sha256_at_event, "operation_id":
                         str(e.operation_id) if e.operation_id else None, "notes": e.notes}
                        for e in it.custody.select_related("actor")],
        })
    ops = (Operation.objects.filter(evidence_item__in=items)
           .select_related("user", "evidence_item").order_by("created_at"))
    findings = list(case.findings.select_related("author", "evidence_item")
                    .order_by("created_at"))
    chain = audit.verify_chain()
    doc = {
        "format": FORMAT, "format_version": 1, "template_version": rep.template_version,
        "report_number": rep.report_number, "generated_at": timezone.now().isoformat(),
        "generated_by": _user(rep.generated_by),
        "case": {"case_number": case.case_number, "title": case.title,
                 "description": case.description, "status": case.status,
                 "created_at": _iso(case.created_at), "created_by": case.created_by.username,
                 "closed_at": _iso(case.closed_at)},
        "members": [{"username": m.user.username, "display_name": m.user.display_name,
                     "role_in_case": m.role_in_case}
                    for m in case.members.select_related("user").order_by("added_at")],
        "evidence": evidence,
        "analyses": [_analysis(o) for o in ops],
        "findings": {"current": [_finding(f) for f in findings if not f.superseded_by_id],
                     "superseded": [_finding(f) for f in findings if f.superseded_by_id]},
        "analyst_conclusion": rep.analyst_conclusion,
        "interpretation": INTERPRETATION,
        "audit": {"chain_valid": chain.valid, "entries": chain.entries_checked,
                  "head_hash": chain.head_hash},
    }
    return doc, checked


def render_pdf(doc: dict[str, Any], json_sha256: str) -> bytes:
    from PIL import ImageFile
    from weasyprint import HTML

    # Importing WeasyPrint sets Pillow's LOAD_TRUNCATED_IMAGES=True process-wide; reports embed
    # no images, so restore the strict default for every other task in this worker.
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    html = render_to_string("reports/case_report.html", {"d": doc, "json_sha256": json_sha256})
    pdf: bytes = HTML(string=html, base_url=None).write_pdf()
    return pdf


def execute(operation_id: str) -> None:
    op = Operation.objects.select_related("user").get(pk=operation_id)
    if op.status in (OperationStatus.SUCCEEDED, OperationStatus.FAILED):
        return
    rep = Report.objects.select_related("case", "generated_by").get(operation=op)
    op.status, op.started_at, op.progress = OperationStatus.RUNNING, timezone.now(), 10
    op.save(update_fields=["status", "started_at", "progress"])
    doc, checked = build_snapshot(rep)
    raw = json.dumps(doc, indent=2, sort_keys=False, ensure_ascii=False, default=str).encode()
    json_sha = hashlib.sha256(raw).hexdigest()
    pdf = render_pdf(doc, json_sha)
    base = rep.report_number.lower()
    with transaction.atomic():
        jf = media_svc.store(raw, role=FileRole.REPORT, user=rep.generated_by,
                             client_filename=f"{base}.json", detected_mime="application/json")
        pf = media_svc.store(pdf, role=FileRole.REPORT, user=rep.generated_by,
                             client_filename=f"{base}.pdf", detected_mime="application/pdf")
        rep.json_file, rep.pdf_file = jf, pf
        rep.sha256_json, rep.sha256_pdf = jf.sha256, pf.sha256
        rep.audit_head_hash = doc["audit"]["head_hash"]
        rep.status = ReportStatus.READY
        rep.save()
        for item, now in checked:
            if now != item.registered_sha256 and item.integrity_status != IntegrityStatus.MISMATCH:
                item.integrity_status = IntegrityStatus.MISMATCH
                item.save(update_fields=["integrity_status"])
            custody(item, CustodyAction.EXPORTED_IN_REPORT, rep.generated_by,
                    sha256=now or "0" * 64, operation=op, report=rep,
                    notes=f"Included in {rep.report_number}")
        op.status, op.progress, op.finished_at = OperationStatus.SUCCEEDED, 100, timezone.now()
        op.result_summary = {"report_id": str(rep.id), "report_number": rep.report_number,
                             "sha256_pdf": pf.sha256, "sha256_json": jf.sha256,
                             "audit_head_hash": rep.audit_head_hash,
                             "evidence_count": len(checked),
                             "integrity_mismatches": sum(1 for i, n in checked
                                                         if n != i.registered_sha256)}
        op.save()
    audit.record("report.generate", actor=rep.generated_by, object_type="report",
                 object_id=rep.id, details={"report_number": rep.report_number,
                                            "case_number": rep.case.case_number,
                                            "sha256": pf.sha256, "count": len(checked)})


def fail_unexpected(operation_id: str) -> None:
    Operation.objects.filter(pk=operation_id, status__in=[OperationStatus.QUEUED,
                                                          OperationStatus.RUNNING]).update(
        status=OperationStatus.FAILED, error_code="INTERNAL_ERROR",
        error_message="Report generation failed unexpectedly", finished_at=timezone.now())
    Report.objects.filter(operation_id=operation_id).update(status=ReportStatus.FAILED)


