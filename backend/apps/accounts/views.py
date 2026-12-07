"""Session authentication endpoints (ADR-002)."""

from __future__ import annotations

from datetime import timedelta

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

from .models import User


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
    }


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
            if candidate:
                candidate.failed_login_count += 1
                if candidate.failed_login_count >= settings.UMBRA_LOGIN_MAX_FAILURES:
                    candidate.locked_until = now + timedelta(
                        seconds=settings.UMBRA_LOGIN_LOCKOUT_SECONDS)
                    candidate.failed_login_count = 0
                candidate.save(update_fields=["failed_login_count", "locked_until"])
            audit.record("auth.login", request=request, actor=candidate, outcome="FAILURE",
                         details={"username": username[:150]})
            raise _GENERIC_FAILURE
        user.failed_login_count = 0
        user.locked_until = None
        user.save(update_fields=["failed_login_count", "locked_until"])
        login(request, user)
        audit.record("auth.login", request=request, actor=user)
        return Response(user_payload(user))


class LogoutView(APIView):
    def post(self, request: Request) -> Response:
        audit.record("auth.logout", request=request)
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    def get(self, request: Request) -> Response:
        return Response(user_payload(user_of(request)))


@method_decorator(sensitive_post_parameters("current_password", "new_password"), name="dispatch")
class PasswordChangeView(APIView):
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
        audit.record("auth.password_change", request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)
