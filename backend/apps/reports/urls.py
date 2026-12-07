from django.urls import path

from . import views

urlpatterns = [
    path("cases/<uuid:case_id>/reports", views.CaseReportsView.as_view()),
    path("reports/<uuid:report_id>", views.ReportDetailView.as_view()),
    path("reports/<uuid:report_id>/download", views.ReportDownloadView.as_view()),
]
