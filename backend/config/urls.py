from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.accounts.urls import admin_urlpatterns
from apps.common import views as common_views

api_v1 = [
    path("auth/", include("apps.accounts.urls")),
    path("admin/", include(admin_urlpatterns)),
    path("", include("apps.operations.urls")),
    path("", include("apps.media_store.urls")),
    path("", include("apps.analysis.urls")),
    path("", include("apps.ml_registry.urls")),
    path("", include("apps.audit.urls")),
    path("", include("apps.cases.urls")),
    path("", include("apps.reports.urls")),
]

urlpatterns = [
    path("healthz", common_views.healthz),
    path("readyz", common_views.readyz),
    path("api/v1/", include(api_v1)),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
]

if settings.DEBUG:
    urlpatterns.append(path("django-admin/", admin.site.urls))
