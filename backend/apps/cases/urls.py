from django.urls import path

from . import collab_views, views

urlpatterns = [
    path("cases", views.CasesView.as_view()),
    path("cases/<uuid:case_id>", views.CaseDetailView.as_view()),
    path("cases/<uuid:case_id>/members", views.MembersView.as_view()),
    path("cases/<uuid:case_id>/members/<str:username>", views.MemberDetailView.as_view()),
    path("cases/<uuid:case_id>/evidence", views.EvidenceListView.as_view()),
    path("cases/<uuid:case_id>/evidence.csv", views.EvidenceExportView.as_view()),
    path("cases/<uuid:case_id>/findings", views.FindingsView.as_view()),
    path("cases/<uuid:case_id>/operations", views.CaseOperationsView.as_view()),
    path("cases/<uuid:case_id>/tasks", collab_views.CaseTasksView.as_view()),
    path("cases/<uuid:case_id>/comments", collab_views.CaseCommentsView.as_view()),
    path("cases/<uuid:case_id>/timeline", collab_views.CaseTimelineView.as_view()),
    path("cases/<uuid:case_id>/bundle.zip", collab_views.CaseBundleView.as_view()),
    path("tasks/mine", collab_views.MyTasksView.as_view()),
    path("tasks/<uuid:task_id>", collab_views.TaskDetailView.as_view()),
    path("evidence/<uuid:evidence_id>", views.EvidenceDetailView.as_view()),
    path("evidence/<uuid:evidence_id>/verify", views.EvidenceVerifyView.as_view()),
    path("evidence/<uuid:evidence_id>/custody", views.CustodyView.as_view()),
    path("evidence/<uuid:evidence_id>/download", views.EvidenceDownloadView.as_view()),
    path("evidence/<uuid:evidence_id>/analyze", views.EvidenceAnalyzeView.as_view()),
]
