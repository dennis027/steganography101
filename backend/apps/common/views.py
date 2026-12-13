from __future__ import annotations

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def service_root(request: HttpRequest) -> JsonResponse:
    return JsonResponse({
        "service": "Umbra API",
        "status": "ok",
        "health": "/healthz",
        "api": "/api/v1/",
        "schema": "/api/schema/",
    })


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok"})


@require_GET
def readyz(request: HttpRequest) -> JsonResponse:
    checks: dict[str, str] = {}
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
        checks["database"] = "ok"
    except Exception:  # noqa: BLE001
        checks["database"] = "error"
    try:
        cache.set("readyz", "1", 5)
        checks["redis"] = "ok" if cache.get("readyz") == "1" else "error"
    except Exception:  # noqa: BLE001
        checks["redis"] = "error"
    try:
        store = settings.UMBRA_STORE_ROOT
        store.mkdir(parents=True, exist_ok=True)
        probe = store / ".readyz"
        probe.write_text("ok")
        probe.unlink()
        checks["storage"] = "ok"
    except Exception:  # noqa: BLE001
        checks["storage"] = "error"
    ok = all(v == "ok" for v in checks.values())
    return JsonResponse({"status": "ok" if ok else "degraded", "checks": checks},
                        status=200 if ok else 503)


def _problem(request: HttpRequest, status: int, code: str, title: str) -> JsonResponse:
    from .middleware import request_id_var

    return JsonResponse({
        "type": f"https://umbra.local/problems/{code.lower().replace('_', '-')}",
        "title": title, "status": status, "code": code, "detail": title,
        "instance": request.path, "request_id": request_id_var.get(),
    }, status=status, content_type="application/problem+json")


def api_not_found(request: HttpRequest, *args: object, **kwargs: object) -> JsonResponse:
    """Unknown /api/ paths answer in the API's own format, also with DEBUG on (no URLconf dump)."""
    return _problem(request, 404, "NOT_FOUND", "Not found")


def handler404(request: HttpRequest, exception: Exception | None = None) -> JsonResponse:
    return _problem(request, 404, "NOT_FOUND", "Not found")


def handler500(request: HttpRequest) -> JsonResponse:
    return _problem(request, 500, "INTERNAL_ERROR", "Internal server error")
