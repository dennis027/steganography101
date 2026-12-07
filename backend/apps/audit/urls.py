from django.urls import path

from . import views

urlpatterns = [
    path("audit", views.AuditListView.as_view()),
    path("audit/verify", views.AuditVerifyView.as_view()),
    path("audit/export.csv", views.AuditExportView.as_view()),
]
