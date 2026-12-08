"""Edge middleware for split deployments (SPA on another origin, API behind a platform proxy).

* ``HealthzMiddleware`` answers ``GET /healthz`` before host validation, so platform health checks
  that use an internal Host header are not rejected as DisallowedHost. It reveals nothing.
* ``CorsMiddleware`` allows the origins in ``UMBRA_FRONTEND_ORIGINS`` (exact match, credentials
  allowed) on ``/api/`` only. Every other origin gets no CORS headers, so browsers block it. CSRF
  protection is unchanged: unsafe requests still need the token and a trusted Origin.
"""

from __future__ import annotations

from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils.cache import patch_vary_headers

ALLOW_METHODS = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
ALLOW_HEADERS = "Accept, Authorization, Content-Type, X-CSRFToken, X-Requested-With, X-Request-ID"
EXPOSE_HEADERS = ("Content-Disposition, X-Request-ID, X-Umbra-Originals, X-Umbra-Removed, "
                  "X-Umbra-Rows, X-Umbra-Truncated")


class HealthzMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path == "/healthz" and request.method in {"GET", "HEAD"}:
            return JsonResponse({"status": "ok"})
        return self.get_response(request)


class CorsMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        origin = request.headers.get("Origin", "")
        allowed = (bool(origin) and request.path.startswith("/api/")
                   and origin in settings.UMBRA_FRONTEND_ORIGINS)
        if allowed and request.method == "OPTIONS" and "Access-Control-Request-Method" in request.headers:
            response = HttpResponse(status=204)
            response["Access-Control-Allow-Methods"] = ALLOW_METHODS
            response["Access-Control-Allow-Headers"] = ALLOW_HEADERS
            response["Access-Control-Max-Age"] = "600"
        else:
            response = self.get_response(request)
        if allowed:
            response["Access-Control-Allow-Origin"] = origin
            response["Access-Control-Allow-Credentials"] = "true"
            response["Access-Control-Expose-Headers"] = EXPOSE_HEADERS
        if settings.UMBRA_FRONTEND_ORIGINS:
            patch_vary_headers(response, ("Origin",))
        return response
