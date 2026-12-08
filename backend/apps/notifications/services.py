"""Create notifications. Never put secrets, payload content or passwords in them."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from django.db import IntegrityError, transaction

from .models import Notification, NotificationLevel

log = logging.getLogger(__name__)

MAX_PER_USER = 200

_KIND_LABEL = {
    "ANALYZE_IMAGE": "Image analysis", "ANALYZE_AUDIO": "Audio analysis", "ML_CLASSIFY": "ML classification",
    "ROBUSTNESS_TEST": "Robustness test", "REPORT_RENDER": "Report", "BATCH_SCAN": "Batch scan",
}


def notify(user: Any, title: str, *, body: str = "", link: str = "", category: str = "system",
           level: str = NotificationLevel.INFO, dedupe_key: str = "") -> Notification | None:
    try:
        with transaction.atomic():
            n = Notification.objects.create(user=user, title=title[:160], body=body[:500],
                                            link=link[:200], category=category[:32], level=level,
                                            dedupe_key=dedupe_key[:80])
    except IntegrityError:  # already notified for this key
        return None
    # Keep each inbox bounded: drop the oldest read notifications beyond the cap.
    stale = (Notification.objects.filter(user=user, read_at__isnull=False)
             .order_by("-created_at").values_list("id", flat=True)[MAX_PER_USER:])
    if stale:
        Notification.objects.filter(id__in=list(stale)).delete()
    return n


def notify_many(users: Iterable[Any], title: str, **kw: Any) -> int:
    seen, count = set(), 0
    for u in users:
        if u.pk in seen:
            continue
        seen.add(u.pk)
        count += notify(u, title, **kw) is not None
    return count


def operation_finished(operation_id: str) -> None:
    """Called by background tasks when they end, successfully or not. Best effort."""
    from apps.operations.models import Operation, OperationStatus

    try:
        op = Operation.objects.select_related("user").get(pk=operation_id)
    except Operation.DoesNotExist:
        return
    if op.status not in (OperationStatus.SUCCEEDED, OperationStatus.FAILED):
        return
    if op.params.get("batch_id"):
        return  # batch members are summarised by one notification for the batch
    label = _KIND_LABEL.get(op.kind, op.kind.replace("_", " ").capitalize())
    ok = op.status == OperationStatus.SUCCEEDED
    body = "" if ok else (op.error_code or "The job did not finish.")
    if op.kind == "BATCH_SCAN" and ok:
        s = op.result_summary
        body = (f"{s.get('total', 0)} files: {s.get('flagged', 0)} flagged, "
                f"{s.get('failed', 0)} failed.")
    try:
        notify(op.user, f"{label} {'completed' if ok else 'failed'}", body=body,
               link=f"/analysis/batch/{op.id}" if op.kind == "BATCH_SCAN" else f"/operations/{op.id}",
               category="operation",
               level=NotificationLevel.SUCCESS if ok else NotificationLevel.WARNING,
               dedupe_key=f"op:{op.id}")
    except Exception:  # a notification must never fail the job
        log.exception("notification failed", extra={"operation_id": operation_id})
