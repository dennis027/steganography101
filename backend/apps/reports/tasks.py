"""Report rendering task. Arguments are operation IDs only (ADR-003)."""

from __future__ import annotations

import logging

from celery import shared_task

log = logging.getLogger(__name__)


@shared_task(name="apps.reports.tasks.render_report")
def render_report(operation_id: str) -> None:
    from . import services

    try:
        services.execute(operation_id)
    except Exception:
        log.exception("report task failed", extra={"operation_id": operation_id})
        services.fail_unexpected(operation_id)
        raise
    finally:
        from apps.notifications.services import operation_finished

        operation_finished(operation_id)
