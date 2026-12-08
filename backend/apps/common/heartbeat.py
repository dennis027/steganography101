"""Last-run timestamps of scheduled jobs, so the health page can tell a stalled beat or worker.

Stored in the cache (Redis) with a long expiry. Best effort: a cache outage never fails a job.
"""

from __future__ import annotations

import functools
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any, TypeVar

from django.core.cache import cache
from django.utils import timezone

log = logging.getLogger(__name__)
TTL = 30 * 86400
F = TypeVar("F", bound=Callable[..., Any])


def _key(job: str) -> str:
    return f"heartbeat:{job}"


def beat(job: str, ok: bool = True) -> None:
    try:
        cache.set(_key(job), {"at": timezone.now().isoformat(), "ok": ok}, TTL)
    except Exception:
        log.warning("heartbeat not recorded", extra={"job": job})


def last(job: str) -> dict[str, Any] | None:
    try:
        v = cache.get(_key(job))
    except Exception:
        return None
    if not isinstance(v, dict):
        return None
    try:
        return {"at": datetime.fromisoformat(v["at"]), "ok": bool(v.get("ok", True))}
    except (KeyError, ValueError):
        return None


def records(job: str) -> Callable[[F], F]:
    """Decorator: record a heartbeat when the job ends, with whether it raised."""
    def deco(fn: F) -> F:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                result = fn(*args, **kwargs)
            except Exception:
                beat(job, ok=False)
                raise
            beat(job)
            return result
        return wrapper  # type: ignore[return-value]
    return deco
