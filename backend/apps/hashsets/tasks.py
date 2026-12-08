from __future__ import annotations

from celery import shared_task


@shared_task(name="hashsets.rescan")
def rescan_hashset(hashset_id: str) -> int:
    """Match existing evidence against one hash set. Receives an ID only."""
    from .services import rescan

    return rescan(hashset_id)
