"""Typed access to the signed-in user.

``request.user`` is typed ``User | AnonymousUser``. Every view behind ``IsAuthenticated`` has a
real user, and this helper narrows the type there. Should it ever run unauthenticated, it fails
closed (401) instead of letting an ``AnonymousUser`` reach a query.
"""

from __future__ import annotations

from typing import Any

from rest_framework.exceptions import NotAuthenticated

from apps.accounts.models import User


def user_of(request: Any) -> User:
    user = getattr(request, "user", None)
    if not isinstance(user, User) or not user.is_authenticated:
        raise NotAuthenticated()
    return user
