"""Celery tasks for ML steganalysis (``ml`` queue). Arguments are operation IDs only (ADR-003)."""

from __future__ import annotations

import logging

from celery import shared_task

log = logging.getLogger(__name__)


@shared_task(name="apps.ml_registry.tasks.run_classify")
def run_classify(operation_id: str) -> None:
    from . import services

    try:
        services.execute(operation_id)
    except Exception:
        log.exception("ml task failed", extra={"operation_id": operation_id})
        services.fail_unexpected(operation_id)
        raise
    finally:
        from apps.notifications.services import operation_finished

        operation_finished(operation_id)
