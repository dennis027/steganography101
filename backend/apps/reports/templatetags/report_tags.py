from __future__ import annotations

from datetime import datetime

try:
    from datetime import UTC
except ImportError:  # pragma: no cover - Python 3.10 compatibility
    from datetime import timezone

    UTC = timezone.utc  # noqa: UP017 - Python 3.10 compatibility

from django import template

register = template.Library()


@register.filter
def ts(value: str | None) -> str:
    """ISO-8601 → '2026-12-07 20:05:42 UTC' (the JSON record keeps full precision)."""
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError:
        return str(value)
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC)
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC")
