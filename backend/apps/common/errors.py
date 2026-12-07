"""RFC 7807 problem+json error responses."""

from __future__ import annotations

from typing import Any

from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .middleware import request_id_var


class ApiProblem(exceptions.APIException):
    """An API error with a stable machine-readable code."""

    def __init__(
        self,
        code: str,
        title: str,
        detail: str = "",
        http_status: int = status.HTTP_400_BAD_REQUEST,
        errors: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail=detail or title)
        self.status_code = http_status
        self.problem_code = code
        self.title = title
        self.errors = errors


_DEFAULT_CODES = {
    400: ("VALIDATION_ERROR", "Request validation failed"),
    401: ("NOT_AUTHENTICATED", "Authentication required"),
    403: ("FORBIDDEN", "You do not have permission to perform this action"),
    404: ("NOT_FOUND", "Resource not found"),
    405: ("METHOD_NOT_ALLOWED", "Method not allowed"),
    413: ("PAYLOAD_TOO_LARGE", "Upload too large"),
    415: ("UNSUPPORTED_MEDIA_TYPE", "Unsupported media type"),
    429: ("THROTTLED", "Too many requests"),
}


def problem_response(
    request: Any, http_status: int, code: str, title: str, detail: str = "",
    errors: dict[str, Any] | None = None,
) -> Response:
    body: dict[str, Any] = {
        "type": f"https://umbra.local/problems/{code.lower().replace('_', '-')}",
        "title": title,
        "status": http_status,
        "code": code,
        "detail": detail or title,
        "instance": getattr(request, "path", ""),
        "request_id": request_id_var.get(),
    }
    if errors:
        body["errors"] = errors
    return Response(body, status=http_status, content_type="application/problem+json")


def problem_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    request = context.get("request")
    if isinstance(exc, ApiProblem):
        return problem_response(request, exc.status_code, exc.problem_code, exc.title,
                                str(exc.detail), exc.errors)
    response = exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, exceptions.PermissionDenied) and request is not None:
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            from apps.audit.services import record

            record("authz.denied", request=request, outcome="DENIED",
                   details={"path": request.path[:200], "method": request.method})
    code, title = _DEFAULT_CODES.get(response.status_code, ("ERROR", "Request failed"))
    if isinstance(exc, (exceptions.NotAuthenticated, exceptions.AuthenticationFailed)):
        code, title = _DEFAULT_CODES[401]
    errors = None
    detail = ""
    if isinstance(exc, exceptions.ValidationError):
        errors = response.data if isinstance(response.data, dict) else {"non_field_errors": response.data}
    elif isinstance(response.data, dict) and "detail" in response.data:
        detail = str(response.data["detail"])
    out = problem_response(request, response.status_code, code, title, detail, errors)
    for header in ("Retry-After", "WWW-Authenticate", "Allow"):
        if header in response:
            out[header] = response[header]
    return out


# Engine error code → HTTP status (engine messages are static and safe to return).
_ENGINE_STATUS = {
    "UNSUPPORTED_MEDIA": 415,
    "LIMIT_EXCEEDED": 413,
    "CAPACITY_EXCEEDED": 422,
    "NO_PAYLOAD_FOUND": 422,
    "HEADER_CORRUPT": 422,
    "UNSUPPORTED_VERSION": 422,
    "PAYLOAD_CORRUPT": 422,
    "PASSWORD_REQUIRED": 422,
    "AUTHENTICATION_FAILED": 422,
    "NO_PAYLOAD_OR_WRONG_PASSWORD": 422,
    "INTEGRITY_MISMATCH": 422,
    "INVALID_PARAMETER": 400,
    "ALGORITHM_MISMATCH": 422,
    "EMBEDDING_FAILED": 422,
    "MODEL_INTEGRITY": 500,
    "UNKNOWN_MODEL": 404,
}


def engine_problem(exc: Exception) -> ApiProblem:
    from umbra.core.errors import UmbraError

    if not isinstance(exc, UmbraError):
        return ApiProblem("PROCESSING_ERROR", "Processing failed", http_status=500)
    status_code = _ENGINE_STATUS.get(exc.code, 422)
    safe_details = {k: v for k, v in exc.details.items() if isinstance(v, (int, float, str, type(None)))
                    and k != "password"}
    return ApiProblem(exc.code, exc.message, exc.message, status_code,
                      errors={"details": safe_details} if safe_details else None)
