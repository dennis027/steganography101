"""User and role administration (Phase 11). Admin only; every change is audited.

Lock-out protection: the last active administrator cannot be deactivated or lose the ADMIN role
(including by themselves). Users are deactivated, never deleted: operations, custody events and
audit entries keep pointing at them. Deactivation ends existing sessions, because Django rejects
inactive users on every request.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.common.errors import ApiProblem
from apps.common.permissions import IsAdmin

from .models import Role, TwoFactor, User, UserRole, UserSession
from .sessions import revoke
from .system import SYSTEM_USERNAME
from .tokens import SessionOnly


def admin_payload(u: User) -> dict[str, Any]:
    return {"id": str(u.id), "username": u.username, "full_name": u.full_name, "email": u.email,
            "roles": sorted(u.role_set()), "is_active": u.is_active,
            "last_login": u.last_login, "date_joined": u.date_joined,
            "locked": bool(u.locked_until),
            "two_factor": TwoFactor.objects.filter(user=u, confirmed_at__isnull=False).exists()}


class UserCreateSerializer(serializers.Serializer):
    username = serializers.RegexField(r"^[A-Za-z0-9_.-]{3,150}$")
    full_name = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    roles = serializers.ListField(child=serializers.ChoiceField(choices=Role.choices),
                                  allow_empty=False, max_length=4)
    password = serializers.CharField(max_length=256, trim_whitespace=False)


class UserUpdateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    roles = serializers.ListField(child=serializers.ChoiceField(choices=Role.choices),
                                  required=False, max_length=4)
    is_active = serializers.BooleanField(required=False)


class PasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(max_length=256, trim_whitespace=False)


def _validate_pw(password: str, user: User, field: str = "password") -> None:
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        raise ApiProblem("VALIDATION_ERROR", "Password does not meet the policy",
                         errors={field: list(exc.messages)}) from None


def _active_admins() -> int:
    return User.objects.filter(is_active=True, roles__role=Role.ADMIN).distinct().count()


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class UsersView(APIView):
    permission_classes = [IsAdmin, SessionOnly]

    def get(self, request: Request) -> Response:
        users = User.objects.exclude(username=SYSTEM_USERNAME).prefetch_related("roles").order_by("username")
        return Response({"results": [admin_payload(u) for u in users],
                         "roles": [{"id": r.value, "label": r.label} for r in Role]})

    def post(self, request: Request) -> Response:
        ser = UserCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        if (v["username"].lower() == SYSTEM_USERNAME
                or User.objects.filter(username__iexact=v["username"]).exists()):
            raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                             errors={"username": ["This username is taken."]})
        user = User(username=v["username"], full_name=v["full_name"], email=v["email"])
        _validate_pw(v["password"], user)
        with transaction.atomic():
            user.set_password(v["password"])
            user.save()
            for r in sorted(set(v["roles"])):
                UserRole.objects.create(user=user, role=r)
        audit.record("admin.user.create", request=request, object_type="user", object_id=user.id,
                     details={"username": user.username, "roles": sorted(set(v["roles"]))})
        return Response(admin_payload(user), status=status.HTTP_201_CREATED)


class UserDetailView(APIView):
    permission_classes = [IsAdmin, SessionOnly]

    def patch(self, request: Request, user_id: str) -> Response:
        user = get_object_or_404(User.objects.exclude(username=SYSTEM_USERNAME), pk=user_id)
        ser = UserUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        v = ser.validated_data
        roles = set(v["roles"]) if "roles" in v else user.role_set()
        active = v.get("is_active", user.is_active)
        loses_admin = user.has_role(Role.ADMIN) and user.is_active and (
            Role.ADMIN not in roles or not active)
        if loses_admin and _active_admins() <= 1:
            raise ApiProblem("LAST_ADMIN", "The last active administrator cannot be removed",
                             "Give another active user the Administrator role first.", 409)
        if "roles" in v and not roles:
            raise ApiProblem("VALIDATION_ERROR", "Request validation failed",
                             errors={"roles": ["A user needs at least one role."]})
        changed: list[str] = []
        with transaction.atomic():
            for f in ("full_name", "email", "is_active"):
                if f in v and getattr(user, f) != v[f]:
                    setattr(user, f, v[f])
                    changed.append(f)
            if changed:
                user.save(update_fields=changed)
            if "roles" in v and roles != user.role_set():
                UserRole.objects.filter(user=user).exclude(role__in=roles).delete()
                for r in roles - user.role_set():
                    UserRole.objects.create(user=user, role=r)
                vars(user).pop("_role_cache", None)
                changed.append("roles")
        if changed:
            audit.record("admin.user.update", request=request, object_type="user",
                         object_id=user.id, details={"username": user.username,
                                                     "fields": changed,
                                                     "roles": sorted(user.role_set()),
                                                     "status": "active" if user.is_active
                                                     else "inactive"})
        return Response(admin_payload(user))


@method_decorator(sensitive_post_parameters("password"), name="dispatch")
class UserPasswordView(APIView):
    """Set a new password (the user should change it at next sign-in); unlocks the account."""

    permission_classes = [IsAdmin, SessionOnly]

    def post(self, request: Request, user_id: str) -> Response:
        user = get_object_or_404(User.objects.exclude(username=SYSTEM_USERNAME), pk=user_id)
        ser = PasswordResetSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        _validate_pw(ser.validated_data["password"], user)
        user.set_password(ser.validated_data["password"])
        user.failed_login_count, user.locked_until = 0, None
        user.save(update_fields=["password", "failed_login_count", "locked_until"])
        revoke(UserSession.objects.filter(user=user))  # a reset ends every existing session
        audit.record("admin.user.password_reset", request=request, object_type="user",
                     object_id=user.id, details={"username": user.username})
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserResetTwoFactorView(APIView):
    """Remove a user's second factor (lost device). They can enrol again after signing in."""

    permission_classes = [IsAdmin, SessionOnly]

    def post(self, request: Request, user_id: str) -> Response:
        user = get_object_or_404(User.objects.exclude(username=SYSTEM_USERNAME), pk=user_id)
        removed = TwoFactor.objects.filter(user=user).delete()[0]
        audit.record("admin.user.reset_2fa", request=request, object_type="user", object_id=user.id,
                     details={"username": user.username, "count": removed})
        return Response(admin_payload(user))


class SystemView(APIView):
    """Read-only effective configuration. Limits are set by environment variables, never here:
    the page shows what is in force so an administrator can check it, without a write path that
    would let a session raise resource limits."""

    permission_classes = [IsAdmin, SessionOnly]

    def get(self, request: Request) -> Response:
        from django.conf import settings

        import umbra
        from umbra.core.registry import list_algorithms
        from umbra.ml import model as ml
        from umbra.video.io import ffmpeg_available

        limit_names = sorted(n for n in dir(settings) if n.startswith("UMBRA_MAX_"))
        limits = [{"name": n, "value": getattr(settings, n),
                   "unit": "bytes" if n.endswith("_BYTES") else
                   ("pixels" if "PIXEL" in n else ("frames" if n.endswith("FRAMES") else ""))}
                  for n in limit_names]
        rest: dict[str, Any] = getattr(settings, "REST_FRAMEWORK", {})
        rates: dict[str, Any] = rest.get("DEFAULT_THROTTLE_RATES") or {}
        throttles = {str(k): str(v) for k, v in rates.items()}
        security = {
            "login_max_failures": settings.UMBRA_LOGIN_MAX_FAILURES,
            "login_lockout_seconds": settings.UMBRA_LOGIN_LOCKOUT_SECONDS,
            "extracted_retention_hours": settings.UMBRA_EXTRACTED_RETENTION_HOURS,
            "throttles": throttles,
            "session_cookie_secure": settings.SESSION_COOKIE_SECURE,
            "debug": settings.DEBUG,
        }
        return Response({
            "engine_version": umbra.__version__,
            "algorithms": len(list_algorithms()),
            "ffmpeg": ffmpeg_available(),
            "models": [{"model_id": m["model_id"], "sha256": m["sha256"]}
                       for m in ml.list_models()],
            "limits": limits,
            "security": security,
        })


class HealthView(APIView):
    """Live health of the database, queues, workers, schedule, storage and security posture."""

    permission_classes = [IsAdmin, SessionOnly]

    def get(self, request: Request) -> Response:
        from apps.common.health import collect

        return Response(collect())
