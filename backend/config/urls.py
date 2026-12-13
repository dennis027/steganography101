from django.conf import settings
from django.contrib import admin
from django.urls import URLPattern, URLResolver, include, path, re_path
from drf_spectacular.views import SpectacularAPIView

from apps.accounts.urls import admin_urlpatterns
from apps.common import views as common_views
from apps.common.search import SearchView

api_v1: list[URLPattern | URLResolver] = [
    path("auth/", include("apps.accounts.urls")),
    path("admin/", include(admin_urlpatterns)),
    path("", include("apps.operations.urls")),
    path("", include("apps.media_store.urls")),
    path("", include("apps.analysis.urls")),
    path("", include("apps.ml_registry.urls")),
    path("", include("apps.audit.urls")),
    path("", include("apps.cases.urls")),
    path("", include("apps.reports.urls")),
    path("", include("apps.tools.urls")),
    path("", include("apps.notifications.urls")),
    path("", include("apps.hashsets.urls")),
    path("search", SearchView.as_view()),
]

urlpatterns = [
    # The API service root is deliberately lightweight for platform probes and browser checks.
    path("", common_views.service_root),
    path("healthz", common_views.healthz),
    path("readyz", common_views.readyz),
    path("api/v1/", include(api_v1)),
    # OpenAPI schema for signed-in users (SERVE_PERMISSIONS). No hosted Swagger UI: it loads
    # scripts from a CDN, which the Content-Security-Policy forbids.
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    re_path(r"^api/", common_views.api_not_found),
]

handler404 = "apps.common.views.handler404"
handler500 = "apps.common.views.handler500"

if settings.DEBUG:
    urlpatterns.append(path("django-admin/", admin.site.urls))
