"""The non-interactive account that scheduled jobs act as (custody and audit need an actor)."""

from __future__ import annotations

from typing import Any

SYSTEM_USERNAME = "umbra-system"


def system_user() -> Any:
    from .models import User

    user, created = User.objects.get_or_create(
        username=SYSTEM_USERNAME,
        defaults={"full_name": "Umbra scheduled jobs", "is_active": False})
    if created:
        user.set_unusable_password()
        user.save(update_fields=["password"])
    return user
