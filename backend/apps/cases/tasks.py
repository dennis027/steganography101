from __future__ import annotations

from typing import Any

from celery import shared_task

from apps.common.heartbeat import records


@shared_task(name="cases.reverify_evidence")
@records("cases.reverify_evidence")
def reverify_evidence() -> dict[str, Any]:
    from .integrity import reverify_all

    return reverify_all().as_dict()


@shared_task(name="cases.task_reminders")
@records("cases.task_reminders")
def task_reminders() -> int:
    from .collab import remind_due_tasks

    return remind_due_tasks()
