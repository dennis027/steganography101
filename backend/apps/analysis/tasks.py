"""Celery tasks for steganalysis. Arguments are operation IDs only (ADR-003)."""

from __future__ import annotations

import logging

from celery import shared_task

log = logging.getLogger(__name__)


@shared_task(name="apps.analysis.tasks.run_analysis")
def run_analysis(operation_id: str) -> None:
    from . import services

    try:
        services.execute(operation_id)
    except Exception:
        log.exception("analysis task failed", extra={"operation_id": operation_id})
        services.fail_unexpected(operation_id)
        raise
    finally:
        from apps.notifications.services import operation_finished

        from .batch import child_finished

        child_finished(operation_id)
        operation_finished(operation_id)
