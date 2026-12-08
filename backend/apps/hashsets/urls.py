from django.urls import path

from . import views

urlpatterns = [
    path("hashsets", views.HashSetsView.as_view()),
    path("hashsets/lookup", views.LookupView.as_view()),
    path("hashsets/matches", views.MatchesView.as_view()),
    path("hashsets/<uuid:hashset_id>", views.HashSetDetailView.as_view()),
    path("hashsets/<uuid:hashset_id>/entries", views.EntriesView.as_view()),
    path("hashsets/<uuid:hashset_id>/entries/<str:sha256>", views.EntryDetailView.as_view()),
    path("hashsets/<uuid:hashset_id>/export.csv", views.ExportView.as_view()),
]
