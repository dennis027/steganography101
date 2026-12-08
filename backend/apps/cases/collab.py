"""Case collaboration: tasks, discussion with @mentions, and the activity timeline.

* Tasks: LEAD/ANALYST members create and update them on a non-closed case; the assignee must be a
  LEAD or ANALYST member. Assignment, reassignment and completion notify the people involved.
* Comments: any member may post on a non-closed case; comments are append-only (database
  trigger). ``@username`` mentions notify members only, so nobody outside the case is told about it.
* Timeline: one chronological feed assembled from the records themselves (audit, custody,
  findings, operations, reports, tasks, comments and hash-set matches). Nothing is stored twice.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.common.errors import ApiProblem
from apps.notifications.services import notify, notify_many

from . import services as svc
from .models import (
    Case,
    CaseComment,
    CaseMember,
    CaseStatus,
    CaseTask,
    TaskStatus,
)

MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9_.\-]{1,150})")


def _member_user(case: Case, username: str, *, writers_only: bool) -> Any:
    qs = CaseMember.objects.filter(case=case, user__username=username, user__is_active=True)
    if writers_only:
        qs = qs.filter(role_in_case__in=svc.WRITE_ROLES)
    m = qs.select_related("user").first()
    return m.user if m else None


# ---- tasks ---------------------------------------------------------------------------------

def create_task(request: Any, case: Case, data: dict[str, Any]) -> CaseTask:
    svc.require_write(case, request.user)
    assignee = _resolve_assignee(case, data.get("assignee"))
    item = _resolve_evidence(case, data.get("evidence_id"))
    task = CaseTask.objects.create(
        case=case, title=data["title"], details=data.get("details", ""),
        priority=data.get("priority", "NORMAL"), assignee=assignee, evidence_item=item,
        due_date=data.get("due_date"), created_by=request.user)
    audit.record("case.task.create", request=request, object_type="case", object_id=case.id,
                 details={"case_number": case.case_number, "kind": task.priority,
                          "username": assignee.username if assignee else None})
    _notify_assigned(request.user, task)
    return task


def update_task(request: Any, task: CaseTask, data: dict[str, Any]) -> CaseTask:
    case = task.case
    svc.require_write(case, request.user)
    changed: list[str] = []
    with transaction.atomic():
        task = CaseTask.objects.select_for_update().get(pk=task.pk)
        prev_assignee = task.assignee_id
        if "assignee" in data:
            task.assignee = _resolve_assignee(case, data["assignee"])
            changed.append("assignee")
        if "evidence_id" in data:
            task.evidence_item = _resolve_evidence(case, data["evidence_id"])
            changed.append("evidence")
        for f in ("title", "details", "priority", "due_date"):
            if f in data:
                setattr(task, f, data[f])
                changed.append(f)
        if "status" in data and data["status"] != task.status:
            task.status = data["status"]
            done = task.status == TaskStatus.DONE
            task.completed_at = timezone.now() if done else None
            task.completed_by = request.user if done else None
            changed.append("status")
        task.save()
    audit.record("case.task.update", request=request, object_type="case", object_id=case.id,
                 details={"case_number": case.case_number, "fields": sorted(changed),
                          "status": task.status})
    if "assignee" in changed and task.assignee_id != prev_assignee:
        _notify_assigned(request.user, task)
    if "status" in changed and task.status == TaskStatus.DONE \
            and task.created_by_id != request.user.pk:
        notify(task.created_by, f"Task done: {task.title}",
               body=f"{case.case_number} · completed by {request.user.username}",
               link=f"/cases/{case.id}?tab=tasks", category="task")
    return task


def delete_task(request: Any, task: CaseTask) -> None:
    case = task.case
    svc.require_write(case, request.user)
    if task.created_by_id != request.user.pk:
        svc.require_manage(case, request.user)
    title = task.title
    task.delete()
    audit.record("case.task.delete", request=request, object_type="case", object_id=case.id,
                 details={"case_number": case.case_number, "reason": title[:120]})


def _resolve_assignee(case: Case, username: str | None) -> Any:
    if not username:
        return None
    user = _member_user(case, username, writers_only=True)
    if user is None:
        raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                         errors={"assignee": ["Assign tasks to a lead or analyst of this case."]})
    return user


def _resolve_evidence(case: Case, evidence_id: Any) -> Any:
    if not evidence_id:
        return None
    item = case.evidence.filter(pk=evidence_id).first()
    if item is None:
        raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                         errors={"evidence_id": ["Not evidence in this case."]})
    return item


def _notify_assigned(actor: Any, task: CaseTask) -> None:
    if task.assignee is None or task.assignee_id == actor.pk:
        return
    due = f" · due {task.due_date:%Y-%m-%d}" if task.due_date else ""
    notify(task.assignee, f"Task assigned: {task.title}",
           body=f"{task.case.case_number} · {task.priority.lower()} priority{due}",
           link=f"/cases/{task.case_id}?tab=tasks", category="task")


def remind_due_tasks(today: date | None = None) -> int:
    """Notify assignees of open tasks due today or overdue (once per task per day)."""
    today = today or timezone.localdate()
    qs = (CaseTask.objects.exclude(status=TaskStatus.DONE).exclude(case__status=CaseStatus.CLOSED)
          .filter(due_date__lte=today, assignee__isnull=False, assignee__is_active=True)
          .select_related("case", "assignee"))
    sent = 0
    for t in qs:
        late = (today - t.due_date).days if t.due_date else 0
        title = f"Task due today: {t.title}" if late == 0 else f"Task overdue ({late} d): {t.title}"
        sent += notify(t.assignee, title, body=t.case.case_number,
                       link=f"/cases/{t.case_id}?tab=tasks", category="task",
                       level="warning" if late else "info",
                       dedupe_key=f"due:{t.id}:{today.isoformat()}") is not None
    return sent


# ---- comments ------------------------------------------------------------------------------

def post_comment(request: Any, case: Case, body: str) -> CaseComment:
    if svc.role_in(case, request.user) is None:
        raise ApiProblem("FORBIDDEN", "Only case members can take part in the discussion",
                         http_status=403)
    if case.status == CaseStatus.CLOSED:
        raise ApiProblem("CASE_CLOSED", "This case is closed",
                         "Reopen the case to continue the discussion.", 409)
    names = {n.rstrip(".") for n in MENTION.findall(body)}
    mentioned = [u for n in sorted(names)
                 if (u := _member_user(case, n, writers_only=False)) is not None
                 and u.pk != request.user.pk]
    with transaction.atomic():
        c = CaseComment.objects.create(case=case, author=request.user, body=body)
        if mentioned:
            c.mentions.set(mentioned)
    audit.record("case.comment", request=request, object_type="case", object_id=case.id,
                 details={"case_number": case.case_number, "count": len(mentioned)})
    snippet = body if len(body) <= 140 else body[:139] + "…"
    notify_many(mentioned, f"{request.user.username} mentioned you in {case.case_number}",
                body=snippet, link=f"/cases/{case.id}?tab=discussion", category="mention",
                dedupe_key=f"mention:{c.id}")
    return c


# ---- timeline ------------------------------------------------------------------------------

TIMELINE_KINDS = ("case", "member", "evidence", "custody", "analysis", "finding", "report",
                  "task", "comment", "hashset")


def _ev(at: Any, kind: str, title: str, actor: str | None = None, link: str = "",
        detail: str = "") -> dict[str, Any]:
    return {"at": at, "kind": kind, "title": title, "actor": actor, "link": link,
            "detail": detail}


def timeline(case: Case, kinds: set[str] | None = None, limit: int = 300) -> list[dict[str, Any]]:
    from apps.audit.models import AuditLogEntry
    from apps.hashsets.models import HashMatch
    from apps.operations.models import Operation

    want = kinds or set(TIMELINE_KINDS)
    out: list[dict[str, Any]] = []
    if "case" in want:
        out.append(_ev(case.created_at, "case", f"Case {case.case_number} opened",
                       case.created_by.username))
    if want & {"case", "member"}:
        actions = [a for a, k in (("case.status", "case"), ("case.member.set", "member"),
                                  ("case.member.remove", "member")) if k in want]
        for e in (AuditLogEntry.objects.filter(object_type="case", object_id=str(case.id),
                                               action__in=actions).order_by("-seq")[:limit]):
            d = e.details or {}
            if e.action == "case.status":
                out.append(_ev(e.at, "case", f"Status set to {str(d.get('status', '')).lower()}",
                               e.actor_label))
            elif e.action == "case.member.set":
                out.append(_ev(e.at, "member", f"{d.get('username')} is now "
                               f"{str(d.get('role', '')).lower()}", e.actor_label))
            else:
                out.append(_ev(e.at, "member", f"{d.get('username')} removed", e.actor_label))
    items = case.evidence.select_related("registered_by", "stored_file")
    if "evidence" in want:
        for it in items[:limit]:
            out.append(_ev(it.registered_at, "evidence", f"{it.evidence_number} registered",
                           it.registered_by.username, f"/evidence/{it.id}",
                           it.stored_file.client_filename))
    if "custody" in want:
        from .models import CustodyEvent

        for c in (CustodyEvent.objects.filter(evidence_item__case=case)
                  .exclude(action__in=("REGISTERED", "ANALYSED"))
                  .select_related("actor", "evidence_item").order_by("-at")[:limit]):
            out.append(_ev(c.at, "custody", f"{c.evidence_item.evidence_number}: "
                           f"{c.action.replace('_', ' ').lower()}", c.actor.username,
                           f"/evidence/{c.evidence_item_id}", c.notes))
    if "analysis" in want:
        for o in (Operation.objects.filter(evidence_item__case=case)
                  .select_related("user", "evidence_item").order_by("-created_at")[:limit]):
            s = o.result_summary or {}
            res = s.get("verdict") or s.get("label") or o.status.lower()
            out.append(_ev(o.created_at, "analysis",
                           f"{o.evidence_item.evidence_number if o.evidence_item else ''} "
                           f"{o.kind.replace('_', ' ').lower()}: {str(res).replace('_', ' ').lower()}",
                           o.user.username, f"/operations/{o.id}"))
    if "finding" in want:
        for f in case.findings.select_related("author", "supersedes").order_by("-created_at")[:limit]:
            corr = hasattr(f, "supersedes") and f.supersedes is not None
            out.append(_ev(f.created_at, "finding",
                           ("Correction: " if corr else "") + f.kind.replace("_", " ").lower(),
                           f.author.username, detail=f.text[:200]))
    if "report" in want:
        for r in case.reports.select_related("generated_by")[:limit]:
            out.append(_ev(r.generated_at, "report", f"Report {r.report_number} "
                           f"{r.status.lower()}", r.generated_by.username))
    if "task" in want:
        for t in case.tasks.select_related("created_by", "completed_by", "assignee")[:limit]:
            out.append(_ev(t.created_at, "task", f"Task added: {t.title}", t.created_by.username,
                           detail=f"assigned to {t.assignee.username}" if t.assignee else ""))
            if t.completed_at:
                out.append(_ev(t.completed_at, "task", f"Task done: {t.title}",
                               t.completed_by.username if t.completed_by else None))
    if "comment" in want:
        for cm in case.comments.select_related("author").order_by("-created_at")[:limit]:
            out.append(_ev(cm.created_at, "comment", "Comment", cm.author.username,
                           detail=cm.body[:200]))
    if "hashset" in want:
        for m in (HashMatch.objects.filter(evidence_item__case=case)
                  .select_related("hashset", "evidence_item")[:limit]):
            out.append(_ev(m.matched_at, "hashset", f"{m.evidence_item.evidence_number} matches "
                           f"hash set {m.hashset.name}", "umbra-system",
                           f"/evidence/{m.evidence_item_id}", m.label))
    out.sort(key=lambda e: e["at"], reverse=True)
    return out[:limit]
