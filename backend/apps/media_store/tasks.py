from __future__ import annotations

from typing import Any

from celery import shared_task


@shared_task(name="media_store.sweep")
def sweep_store() -> dict[str, Any]:
    from .sweeper import sweep

    return sweep().as_dict()
