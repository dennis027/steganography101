"""Session authentication endpoints (ADR-002)."""

from __future__ import annotations

import time
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.common.auth import user_of
from apps.common.errors import ApiProblem

from . import signin
from .models import TwoFactor, User, UserSession
from .security import decrypt_secret, use_recovery_code, verify_totp
from .sessions import revoke
from .tokens import SessionOnly

MFA_USER, MFA_AT = "umbra_mfa_user", "umbra_mfa_at"
MFA_TTL_SECONDS = 300


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=256, trim_whitespace=False)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(max_length=256, trim_whitespace=False)
    new_password = serializers.CharField(max_length=256, trim_whitespace=False)


def user_payload(user: User) -> dict:
    return {
        "id": str(user.id),
        "username": user.username,
        "full_name": user.full_name,
        "email": user.email,
        "roles": sorted(user.role_set()),
        "two_factor": has_two_factor(user),
    }


def has_two_factor(user: User) -> bool:
    tf = TwoFactor.objects.filter(user=user).only("confirmed_at").first()
    return bool(tf and tf.confirmed_at)


_GENERIC_FAILURE = ApiProblem("INVALID_CREDENTIALS", "Invalid username or password",
                              http_status=status.HTTP_401_UNAUTHORIZED)


class CsrfView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @method_decorator(ensure_csrf_cookie)
    def get(self, request: Request) -> Response:
        return Response({"csrfToken": get_token(request)})


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
@method_decorator(csrf_protect, name="dispatch")  # DRF skips CSRF for anonymous users
class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request: Request) -> Response:
        ser = LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        username = ser.validated_data["username"]
        candidate = User.objects.filter(username=username).first()
        now = timezone.now()
        if candidate and candidate.locked_until and candidate.locked_until > now:
            audit.record("auth.login", request=request, actor=candidate, outcome="DENIED",
                         details={"reason": "locked", "username": username})
            raise ApiProblem("ACCOUNT_LOCKED", "Account temporarily locked",
                             "Too many failed attempts. Try again later.", 423)
        user = authenticate(request, username=username, password=ser.validated_data["password"])
        if user is None or not user.is_active:
            signin.failed_attempt(request)
            if candidate:
                _register_failure(candidate, request)
            audit.record("auth.login", request=request, actor=candidate, outcome="FAILURE",
                         details={"username": username[:150]})
            raise _GENERIC_FAILURE
        if has_two_factor(user):
            # Password accepted; the session is not signed in until the second factor passes.
            request.session[MFA_USER], request.session[MFA_AT] = str(user.id), int(time.time())
            audit.record("auth.login", request=request, actor=user, outcome="SUCCESS",
                         details={"method": "password", "status": "second_factor_required"})
            return Response({"mfa_required": True})
        return _complete_login(request, user, "password")


def _register_failure(user: User, request: Request) -> None:
    user.failed_login_count += 1
    locked = user.failed_login_count >= settings.UMBRA_LOGIN_MAX_FAILURES
    if locked:
        user.locked_until = timezone.now() + timedelta(seconds=settings.UMBRA_LOGIN_LOCKOUT_SECONDS)
        user.failed_login_count = 0
    user.save(update_fields=["failed_login_count", "locked_until"])
    if locked:
        signin.account_locked(request, user)


def _complete_login(request: Request, user: User, method: str) -> Response:
    user.failed_login_count = 0
    user.locked_until = None
    user.save(update_fields=["failed_login_count", "locked_until"])
    login(request, user)
    audit.record("auth.login", request=request, actor=user, details={"method": method})
    signin.record_success(request, user)
    return Response(user_payload(user))


class LoginVerifySerializer(serializers.Serializer):
    code = serializers.CharField(max_length=32, trim_whitespace=True)


@method_decorator(sensitive_post_parameters("code"), name="dispatch")
@method_decorator(csrf_protect, name="dispatch")
class LoginVerifyView(APIView):
    """Second step of sign-in: a TOTP code or a one-time recovery code."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request: Request) -> Response:
        ser = LoginVerifySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        uid, at = request.session.get(MFA_USER), int(request.session.get(MFA_AT, 0))
        if not uid or time.time() - at > MFA_TTL_SECONDS:
            request.session.pop(MFA_USER, None)
            raise ApiProblem("MFA_EXPIRED", "Sign-in step expired",
                             "Enter your username and password again.", 401)
        user = User.objects.filter(pk=uid, is_active=True).select_related("two_factor").first()
        if user is None or not has_two_factor(user):
            raise _GENERIC_FAILURE
        if user.locked_until and user.locked_until > timezone.now():
            raise ApiProblem("ACCOUNT_LOCKED", "Account temporarily locked",
                             "Too many failed attempts. Try again later.", 423)
        tf = user.two_factor
        code = ser.validated_data["code"]
        step = verify_totp(decrypt_secret(tf.secret_enc), code, tf.last_step)
        if step is not None:
            tf.last_step = step
            tf.save(update_fields=["last_step"])
            method = "totp"
        elif use_recovery_code(tf, code):
            method = "recovery_code"
        else:
            signin.failed_attempt(request)
            _register_failure(user, request)
            audit.record("auth.login", request=request, actor=user, outcome="FAILURE",
                         details={"method": "totp", "reason": "bad_code"})
            raise ApiProblem("INVALID_CODE", "That code is not valid",
                             "Check the time on your device and try the current code.", 401)
        request.session.pop(MFA_USER, None)
        request.session.pop(MFA_AT, None)
        return _complete_login(request, user, method)


class LogoutView(APIView):
    def post(self, request: Request) -> Response:
        audit.record("auth.logout", request=request)
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProfileSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True)


class MeView(APIView):
    def get_permissions(self) -> list[Any]:
        return [SessionOnly()] if self.request.method == "PATCH" else list(super().get_permissions())

    def get(self, request: Request) -> Response:
        return Response(user_payload(user_of(request)))

    def patch(self, request: Request) -> Response:
        ser = ProfileSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        user = user_of(request)
        fields = sorted(ser.validated_data)
        for k, v in ser.validated_data.items():
            setattr(user, k, v.strip())
        if fields:
            user.save(update_fields=fields)
        audit.record("auth.profile", request=request, details={"fields": fields})
        return Response(user_payload(user))


@method_decorator(sensitive_post_parameters("current_password", "new_password"), name="dispatch")
class PasswordChangeView(APIView):
    permission_classes = [SessionOnly]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request: Request) -> Response:
        ser = PasswordChangeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        user = user_of(request)
        if not user.check_password(ser.validated_data["current_password"]):
            audit.record("auth.password_change", request=request, outcome="FAILURE")
            raise ApiProblem("INVALID_CREDENTIALS", "Current password is incorrect",
                             http_status=400)
        try:
            validate_password(ser.validated_data["new_password"], user)
        except DjangoValidationError as exc:
            raise ApiProblem("VALIDATION_ERROR", "Password does not meet the policy",
                             errors={"new_password": list(exc.messages)}) from None
        user.set_password(ser.validated_data["new_password"])
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)
        others = revoke(UserSession.objects.filter(user=user)
                        .exclude(session_key=request.session.session_key))
        audit.record("auth.password_change", request=request, details={"count": others})
        return Response(status=status.HTTP_204_NO_CONTENT)
