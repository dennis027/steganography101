"""Bearer authentication with personal API tokens, and the guard that keeps token holders away
from account-security endpoints (tokens cannot mint tokens, change passwords or touch 2FA)."""

from __future__ import annotations

import hmac
from datetime import timedelta
from typing import Any

from django.utils import timezone
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from .models import ApiToken
from .security import TOKEN_PREFIX, token_hash


class ApiTokenAuthentication(BaseAuthentication):
    keyword = b"bearer"

    def authenticate(self, request: Request) -> tuple[Any, ApiToken] | None:
        parts = get_authorization_header(request).split()
        if not parts or parts[0].lower() != self.keyword:
            return None
        if len(parts) != 2:
            raise exceptions.AuthenticationFailed("Malformed Authorization header.")
        raw = parts[1].decode("ascii", "replace")
        if not raw.startswith(TOKEN_PREFIX) or raw.count("_") < 2:
            raise exceptions.AuthenticationFailed("Invalid token.")
        prefix = raw[len(TOKEN_PREFIX):].split("_", 1)[0]
        tok = ApiToken.objects.select_related("user").filter(prefix=prefix).first()
        now = timezone.now()
        if (tok is None or not hmac.compare_digest(tok.token_hash, token_hash(raw))
                or tok.revoked_at is not None or tok.expires_at <= now or not tok.user.is_active):
            raise exceptions.AuthenticationFailed("Invalid or expired token.")
        if tok.last_used_at is None or now - tok.last_used_at > timedelta(minutes=1):
            ApiToken.objects.filter(pk=tok.pk).update(last_used_at=now)
        return tok.user, tok

    def authenticate_header(self, request: Request) -> str:
        return 'Bearer realm="api"'


class SessionOnly(BasePermission):
    """Account-security endpoints need an interactive session, never an API token."""

    message = "This action needs a signed-in browser session, not an API token."

    def has_permission(self, request: Request, view: Any) -> bool:
        return bool(request.user and request.user.is_authenticated
                    and not isinstance(request.auth, ApiToken))
