"""Track which Django sessions belong to which user, so they can be listed and revoked."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.contrib.sessions.models import Session
from django.dispatch import receiver
from django.http import HttpRequest, HttpResponse
from django.utils import timezone

from .models import UserSession

TOUCH_EVERY = timedelta(minutes=5)


def _ip(request: HttpRequest) -> str | None:
    from apps.common.permissions import client_ip

    return client_ip(request) or None


@receiver(user_logged_in)
def _on_login(sender: Any, request: HttpRequest, user: Any, **kw: Any) -> None:
    key = request.session.session_key if request is not None else None
    if not key:
        return
    UserSession.objects.update_or_create(session_key=key, defaults={
        "user": user, "ip": _ip(request),
        "user_agent": request.META.get("HTTP_USER_AGENT", "")[:256]})


@receiver(user_logged_out)
def _on_logout(sender: Any, request: HttpRequest, user: Any, **kw: Any) -> None:
    key = request.session.session_key if request is not None else None
    if key:
        UserSession.objects.filter(session_key=key).delete()


def revoke(sessions: Any) -> int:
    keys = list(sessions.values_list("session_key", flat=True))
    Session.objects.filter(session_key__in=keys).delete()
    return int(UserSession.objects.filter(session_key__in=keys).delete()[0])


def live_sessions(user: Any) -> Any:
    """Drop index rows whose session has expired or vanished, then return the rest."""
    rows = UserSession.objects.filter(user=user)
    alive = set(Session.objects.filter(session_key__in=rows.values("session_key"),
                                       expire_date__gt=timezone.now())
                .values_list("session_key", flat=True))
    rows.exclude(session_key__in=alive).delete()
    return UserSession.objects.filter(user=user)


class SessionTouchMiddleware:
    """Refresh last_seen_at at most every few minutes (no write on every request)."""

    def __init__(self, get_response: Any) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response: HttpResponse = self.get_response(request)
        user = getattr(request, "user", None)
        key = getattr(getattr(request, "session", None), "session_key", None)
        if key and user is not None and user.is_authenticated:
            cutoff = timezone.now() - TOUCH_EVERY
            UserSession.objects.filter(session_key=key, last_seen_at__lt=cutoff) \
                .update(last_seen_at=timezone.now())
        return response
