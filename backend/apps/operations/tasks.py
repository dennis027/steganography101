"""Celery tasks for media operations (``media`` queue). Arguments are IDs only (ADR-003)."""

from __future__ import annotations

import logging

from celery import shared_task

log = logging.getLogger(__name__)


@shared_task(name="apps.operations.tasks.run_robustness")
def run_robustness(operation_id: str) -> None:
    from .services import robustness

    try:
        robustness.execute(operation_id)
    except Exception:
        log.exception("robustness task failed", extra={"operation_id": operation_id})
        robustness.fail_unexpected(operation_id)
        raise
    finally:
        from apps.notifications.services import operation_finished

        operation_finished(operation_id)
