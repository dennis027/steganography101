"""Case export bundle: one ZIP with the case record, custody, findings, reports and a manifest.

The bundle is self-verifying: ``SHA256SUMS`` lists the SHA-256 of every other file, so the
recipient can run ``sha256sum -c SHA256SUMS``. Evidence originals are optional, offered only to
case members (auditors verify integrity, they do not take copies), and each is re-hashed against
its registered SHA-256 before it is written; a mismatching original is left out and listed.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import tempfile
import zipfile
from typing import IO, Any

from django.conf import settings
from django.utils import timezone

from apps.common.errors import ApiProblem
from apps.media_store import storage

from . import collab
from . import services as svc
from .models import Case, CustodyAction, Finding

README = """Umbra case export bundle
=======================

Case:      {case_number} - {title}
Exported:  {exported_at} by {exported_by}
Originals: {originals}

Contents
  case.json              case details and members
  evidence.csv / .json   evidence register with registered SHA-256 values
  custody.json           chain of custody for every evidence item
  findings.json          findings, including corrections (supersedes links)
  tasks.json             case tasks
  discussion.json        case discussion (append-only)
  timeline.json          activity timeline
  hashset_matches.json   evidence identical to entries in known-hash sets
  reports/               generated PDF and JSON reports
  originals/             evidence originals, if included
  SHA256SUMS             SHA-256 of every file above

Verify the bundle:  sha256sum -c SHA256SUMS
Verify an original: its SHA-256 must equal registered_sha256 in evidence.csv.

Steganalysis results in this bundle are statistical indications with stated limits,
not proof. Read each finding together with its kind and the cited analysis.
"""


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")[:80] or "file"


def _json(obj: Any) -> bytes:
    return json.dumps(obj, indent=2, sort_keys=True, default=str).encode()


def _user(u: Any) -> str | None:
    return u.username if u else None


def build(request: Any, case: Case, include_originals: bool) -> tuple[IO[bytes], dict[str, Any]]:
    """Write the ZIP to an anonymous temporary file and return it rewound, with a summary."""
    user = request.user
    if include_originals and svc.role_in(case, user) is None:
        raise ApiProblem("FORBIDDEN", "Only case members can export evidence originals",
                         "Export the bundle without originals instead.", 403)
    items = list(case.evidence.select_related("stored_file", "registered_by")
                 .prefetch_related("hash_matches__hashset").order_by("registered_at"))
    if include_originals:
        total = sum(i.stored_file.size_bytes for i in items)
        if total > settings.UMBRA_BUNDLE_MAX_BYTES:
            raise ApiProblem("LIMIT_EXCEEDED", "The originals are too large for one bundle",
                             f"They total {total} bytes; the limit is "
                             f"{settings.UMBRA_BUNDLE_MAX_BYTES}. Export without originals.", 413)

    settings.UMBRA_TMP_ROOT.mkdir(parents=True, exist_ok=True)
    # Not a context manager: FileResponse streams this file and closes (so deletes) it after.
    out = tempfile.TemporaryFile(dir=settings.UMBRA_TMP_ROOT)  # noqa: SIM115
    summary: dict[str, Any] = {"evidence": len(items), "originals": 0, "skipped": [],
                               "reports": 0}
    try:
        _write(out, request, case, items, include_originals, [], summary)
    except BaseException:
        out.close()
        raise
    out.seek(0)
    return out, summary


def _write(out: IO[bytes], request: Any, case: Case, items: list[Any], include_originals: bool,
           sums: list[tuple[str, str]], summary: dict[str, Any]) -> None:
    user = request.user
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        def put(name: str, data: bytes) -> None:
            z.writestr(f"{case.case_number}/{name}", data)
            sums.append((hashlib.sha256(data).hexdigest(), name))

        members = case.members.select_related("user", "added_by").order_by("added_at")
        put("case.json", _json({
            "case_number": case.case_number, "title": case.title, "description": case.description,
            "status": case.status, "created_by": _user(case.created_by),
            "created_at": case.created_at, "closed_at": case.closed_at,
            "members": [{"username": m.user.username, "role": m.role_in_case,
                         "added_by": _user(m.added_by), "added_at": m.added_at} for m in members],
        }))
        ev_rows = [{
            "evidence_number": i.evidence_number, "filename": i.stored_file.client_filename,
            "registered_sha256": i.registered_sha256, "md5": i.stored_file.md5,
            "size_bytes": i.stored_file.size_bytes, "mime": i.stored_file.detected_mime,
            "source": i.source_description, "acquired_at": i.acquired_at,
            "registered_by": _user(i.registered_by), "registered_at": i.registered_at,
            "integrity": i.integrity_status, "last_verified_at": i.last_verified_at,
        } for i in items]
        put("evidence.json", _json(ev_rows))
        buf = io.StringIO()
        w = csv.writer(buf)
        cols = list(ev_rows[0]) if ev_rows else ["evidence_number", "registered_sha256"]
        w.writerow(cols)
        for r in ev_rows:
            w.writerow(["" if r[c] is None else r[c] for c in cols])
        put("evidence.csv", buf.getvalue().encode())
        put("custody.json", _json({i.evidence_number: [
            {"action": c.action, "actor": _user(c.actor), "at": c.at,
             "sha256_at_event": c.sha256_at_event, "operation_id": c.operation_id,
             "report_id": c.report_id, "notes": c.notes}
            for c in i.custody.select_related("actor").order_by("at", "id")] for i in items}))
        put("findings.json", _json([
            {"id": f.id, "kind": f.kind, "text": f.text, "author": _user(f.author),
             "created_at": f.created_at,
             "evidence_number": f.evidence_item.evidence_number if f.evidence_item else None,
             "operation_id": f.operation_id, "superseded_by": f.superseded_by_id}
            for f in Finding.objects.filter(case=case).select_related("author", "evidence_item")
            .order_by("created_at")]))
        put("tasks.json", _json([
            {"title": t.title, "details": t.details, "status": t.status, "priority": t.priority,
             "assignee": _user(t.assignee), "due_date": t.due_date,
             "created_by": _user(t.created_by), "created_at": t.created_at,
             "completed_by": _user(t.completed_by), "completed_at": t.completed_at}
            for t in case.tasks.select_related("assignee", "created_by", "completed_by")]))
        put("discussion.json", _json([
            {"author": _user(c.author), "body": c.body, "created_at": c.created_at}
            for c in case.comments.select_related("author").order_by("created_at")]))
        put("timeline.json", _json(collab.timeline(case, limit=2000)))
        put("hashset_matches.json", _json([
            {"evidence_number": i.evidence_number, "hashset": m.hashset.name,
             "category": m.hashset.category, "label": m.label, "matched_at": m.matched_at}
            for i in items for m in i.hash_matches.all()]))
        for rep in case.reports.select_related("pdf_file", "json_file").order_by("generated_at"):
            for f, ext in ((rep.pdf_file, "pdf"), (rep.json_file, "json")):
                if f is None:
                    continue
                try:
                    put(f"reports/{rep.report_number}.{ext}", storage.read_bytes(f.sha256))
                    summary["reports"] += 1
                except storage.IntegrityError:
                    summary["skipped"].append(f"{rep.report_number}.{ext}")
        if include_originals:
            for i in items:
                try:
                    data = svc.evidence_bytes(i)
                except ApiProblem:
                    summary["skipped"].append(i.evidence_number)
                    continue
                put(f"originals/{i.evidence_number}_{_safe(i.stored_file.client_filename)}", data)
                svc.custody(i, CustodyAction.DOWNLOADED, user,
                            notes="Included in a case export bundle (hash verified first)")
                summary["originals"] += 1
        readme = README.format(
            case_number=case.case_number, title=case.title,
            exported_at=timezone.now().isoformat(timespec="seconds"), exported_by=user.username,
            originals=(f"{summary['originals']} included" if include_originals else "not included"))
        if summary["skipped"]:
            readme += ("\nLeft out because they failed integrity verification: "
                       + ", ".join(summary["skipped"]) + "\n")
        put("README.txt", readme.encode())
        z.writestr(f"{case.case_number}/SHA256SUMS",
                   "".join(f"{h}  {n}\n" for h, n in sums).encode())
