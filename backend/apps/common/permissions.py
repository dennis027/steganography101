"""Role-based permission classes (authorisation matrix, threat model §5)."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from apps.accounts.models import Role


class _RolePermission(BasePermission):
    roles: tuple[str, ...] = ()
    message = "You do not have permission to perform this action"

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.has_role(*self.roles))


def roles_required(*roles: str) -> type[BasePermission]:
    """Build a permission class allowing any of ``roles``."""
    name = "Requires_" + "_or_".join(r.title() for r in roles)
    return type(name, (_RolePermission,), {"roles": roles})


IsOperator = roles_required(Role.OPERATOR)
IsOperatorOrInvestigator = roles_required(Role.OPERATOR, Role.INVESTIGATOR)
IsInvestigator = roles_required(Role.INVESTIGATOR)
IsAuditorOrAdmin = roles_required(Role.AUDITOR, Role.ADMIN)
IsAdmin = roles_required(Role.ADMIN)


def client_ip(request: Any) -> str | None:
    """Client IP as seen by the edge.

    Each trusted proxy appends one address to X-Forwarded-For, so with ``UMBRA_PROXY_HOPS`` proxies
    the client is that many entries from the right. Entries further left are client-supplied and
    never trusted.
    """
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            hops = int(getattr(settings, "UMBRA_PROXY_HOPS", 1))
            return str(parts[-hops] if len(parts) >= hops else parts[0])
    remote = request.META.get("REMOTE_ADDR")
    return str(remote) if remote else None
