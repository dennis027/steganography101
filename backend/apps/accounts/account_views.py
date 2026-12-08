"""Self-service account security: sessions, two-factor authentication and API tokens."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.common.auth import user_of
from apps.common.errors import ApiProblem

from .models import ApiToken, TwoFactor, UserSession
from .security import (
    b32,
    decrypt_secret,
    encrypt_secret,
    new_recovery_codes,
    new_secret,
    new_token,
    otpauth_uri,
    recovery_hash,
    token_hash,
    verify_totp,
)
from .sessions import live_sessions, revoke
from .tokens import SessionOnly

MAX_TOKENS = 20
TOKEN_DAYS = (7, 30, 90, 365)


class AccountView(APIView):
    permission_classes = [SessionOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


# ---- sessions ------------------------------------------------------------------------------

def _session_json(s: UserSession, current: str | None) -> dict[str, Any]:
    return {"id": s.pk, "created_at": s.created_at, "last_seen_at": s.last_seen_at, "ip": s.ip,
            "user_agent": s.user_agent, "current": s.session_key == current}


class SessionsView(AccountView):
    throttle_classes: list = []

    def get(self, request: Request) -> Response:
        cur = request.session.session_key
        return Response({"results": [_session_json(s, cur) for s in live_sessions(user_of(request))]})


class SessionDetailView(AccountView):
    def delete(self, request: Request, pk: int) -> Response:
        s = get_object_or_404(UserSession, pk=pk, user=user_of(request))
        if s.session_key == request.session.session_key:
            raise ApiProblem("VALIDATION_ERROR", "Use sign out to end the current session",
                             http_status=400)
        revoke(UserSession.objects.filter(pk=s.pk))
        audit.record("auth.session.revoke", request=request, details={"count": 1})
        return Response(status=status.HTTP_204_NO_CONTENT)


class SessionsRevokeOthersView(AccountView):
    def post(self, request: Request) -> Response:
        n = revoke(UserSession.objects.filter(user=user_of(request))
                   .exclude(session_key=request.session.session_key))
        audit.record("auth.session.revoke", request=request, details={"count": n})
        return Response({"revoked": n})


# ---- two-factor -----------------------------------------------------------------------------

class CodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=32)


class DisableSerializer(serializers.Serializer):
    password = serializers.CharField(max_length=256, trim_whitespace=False)
    code = serializers.CharField(max_length=32)


def _status(user: Any) -> dict[str, Any]:
    tf = TwoFactor.objects.filter(user=user).first()
    enabled = bool(tf and tf.confirmed_at)
    return {"enabled": enabled, "confirmed_at": tf.confirmed_at if enabled and tf else None,
            "recovery_codes_left": len(tf.recovery_hashes) if enabled and tf else 0}


def _check_code(tf: TwoFactor, code: str) -> bool:
    step = verify_totp(decrypt_secret(tf.secret_enc), code, tf.last_step)
    if step is None:
        return False
    tf.last_step = step
    tf.save(update_fields=["last_step"])
    return True


def _fresh_codes(tf: TwoFactor) -> list[str]:
    codes = new_recovery_codes()
    tf.recovery_hashes = [recovery_hash(c) for c in codes]
    tf.save(update_fields=["recovery_hashes"])
    return codes


class TwoFactorView(AccountView):
    throttle_classes: list = []

    def get(self, request: Request) -> Response:
        return Response(_status(user_of(request)))


class TwoFactorSetupView(AccountView):
    """Start (or restart) enrolment. The key is shown here once; nothing is active until confirm."""

    def post(self, request: Request) -> Response:
        user = user_of(request)
        if _status(user)["enabled"]:
            raise ApiProblem("CONFLICT", "Two-factor authentication is already on",
                             "Turn it off first to enrol a new device.", 409)
        raw = new_secret()
        TwoFactor.objects.update_or_create(user=user, defaults={
            "secret_enc": encrypt_secret(raw), "confirmed_at": None, "last_step": 0,
            "recovery_hashes": []})
        audit.record("auth.2fa.setup", request=request)
        return Response({"secret": b32(raw), "otpauth_uri": otpauth_uri(raw, user.username),
                         "issuer": "Umbra", "digits": 6, "period": 30})


@method_decorator(sensitive_post_parameters("code"), name="dispatch")
class TwoFactorConfirmView(AccountView):
    def post(self, request: Request) -> Response:
        ser = CodeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = user_of(request)
        tf = TwoFactor.objects.filter(user=user, confirmed_at__isnull=True).first()
        if tf is None:
            raise ApiProblem("CONFLICT", "No enrolment in progress", http_status=409)
        if not _check_code(tf, ser.validated_data["code"]):
            audit.record("auth.2fa.enable", request=request, outcome="FAILURE")
            raise ApiProblem("INVALID_CODE", "That code is not valid",
                             "Check the time on your device and enter the current code.", 400)
        tf.confirmed_at = timezone.now()
        tf.save(update_fields=["confirmed_at"])
        codes = _fresh_codes(tf)
        audit.record("auth.2fa.enable", request=request)
        return Response({**_status(user), "recovery_codes": codes})


@method_decorator(sensitive_post_parameters("password", "code"), name="dispatch")
class TwoFactorDisableView(AccountView):
    def post(self, request: Request) -> Response:
        ser = DisableSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = user_of(request)
        tf = TwoFactor.objects.filter(user=user, confirmed_at__isnull=False).first()
        if tf is None:
            raise ApiProblem("CONFLICT", "Two-factor authentication is not on", http_status=409)
        if not user.check_password(ser.validated_data["password"]) or \
                not _check_code(tf, ser.validated_data["code"]):
            audit.record("auth.2fa.disable", request=request, outcome="FAILURE")
            raise ApiProblem("INVALID_CREDENTIALS", "Password or code is not valid", http_status=400)
        tf.delete()
        audit.record("auth.2fa.disable", request=request)
        return Response(_status(user))


@method_decorator(sensitive_post_parameters("code"), name="dispatch")
class RecoveryCodesView(AccountView):
    def post(self, request: Request) -> Response:
        ser = CodeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = user_of(request)
        tf = TwoFactor.objects.filter(user=user, confirmed_at__isnull=False).first()
        if tf is None or not _check_code(tf, ser.validated_data["code"]):
            raise ApiProblem("INVALID_CODE", "That code is not valid", http_status=400)
        codes = _fresh_codes(tf)
        audit.record("auth.2fa.recovery_codes", request=request)
        return Response({**_status(user), "recovery_codes": codes})


# ---- API tokens -----------------------------------------------------------------------------

class TokenCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    expires_in_days = serializers.ChoiceField(choices=TOKEN_DAYS, default=30)


def _token_json(t: ApiToken) -> dict[str, Any]:
    now = timezone.now()
    state = "revoked" if t.revoked_at else "expired" if t.expires_at <= now else "active"
    return {"id": str(t.id), "name": t.name, "prefix": f"umb_{t.prefix}", "created_at": t.created_at,
            "expires_at": t.expires_at, "last_used_at": t.last_used_at, "revoked_at": t.revoked_at,
            "state": state}


class TokensView(AccountView):
    throttle_classes: list = []

    def get(self, request: Request) -> Response:
        return Response({"results": [_token_json(t) for t in ApiToken.objects.filter(user=user_of(request))],
                         "expiry_days": list(TOKEN_DAYS)})

    def post(self, request: Request) -> Response:
        ser = TokenCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = user_of(request)
        active = ApiToken.objects.filter(user=user, revoked_at__isnull=True,
                                         expires_at__gt=timezone.now()).count()
        if active >= MAX_TOKENS:
            raise ApiProblem("LIMIT_REACHED", "Too many active tokens",
                             f"Revoke one first (limit {MAX_TOKENS}).", 409)
        raw, prefix = new_token()
        with transaction.atomic():
            t = ApiToken.objects.create(user=user, name=ser.validated_data["name"].strip(), prefix=prefix,
                                        token_hash=token_hash(raw),
                                        expires_at=timezone.now() + timedelta(
                                            days=int(ser.validated_data["expires_in_days"])))
        audit.record("auth.token.create", request=request, object_type="api_token", object_id=t.id,
                     details={"path": f"umb_{prefix}"})
        return Response({**_token_json(t), "token": raw}, status=status.HTTP_201_CREATED)


class TokenDetailView(AccountView):
    def delete(self, request: Request, pk: str) -> Response:
        t = get_object_or_404(ApiToken, pk=pk, user=user_of(request))
        if t.revoked_at is None:
            t.revoked_at = timezone.now()
            t.save(update_fields=["revoked_at"])
            audit.record("auth.token.revoke", request=request, object_type="api_token", object_id=t.id,
                         details={"path": f"umb_{t.prefix}"})
        return Response(_token_json(t))


# ---- sign-in activity ----------------------------------------------------------------------

class SignInActivityView(AccountView):
    """Recent sign-in attempts on this account and the devices it is known to use."""

    throttle_classes: list = []

    def get(self, request: Request) -> Response:
        from apps.audit.models import AuditLogEntry

        from .models import LoginDevice
        from .signin import describe

        user = user_of(request)
        rows = (AuditLogEntry.objects.filter(action="auth.login", actor=user)
                .order_by("-seq")[:50])
        history = [{
            "at": e.at, "outcome": e.outcome, "ip": e.actor_ip, "device": describe(e.user_agent),
            "method": (e.details or {}).get("method"),
            "step": "password accepted, code pending"
            if (e.details or {}).get("status") == "second_factor_required" else None,
            "reason": (e.details or {}).get("reason"),
        } for e in rows]
        devices = [{"id": d.pk, "label": d.label, "network": d.network, "last_ip": d.last_ip,
                    "first_seen_at": d.first_seen_at, "last_seen_at": d.last_seen_at,
                    "sign_ins": d.sign_ins}
                   for d in LoginDevice.objects.filter(user=user)]
        return Response({"history": history, "devices": devices,
                         "locked_until": user.locked_until,
                         "failed_login_count": user.failed_login_count})


class DeviceDetailView(AccountView):
    throttle_classes: list = []

    def delete(self, request: Request, pk: int) -> Response:
        from .models import LoginDevice

        dev = get_object_or_404(LoginDevice, pk=pk, user=user_of(request))
        dev.delete()
        audit.record("account.device.forget", request=request, object_type="user",
                     object_id=request.user.pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
