from django.urls import path

from . import views

urlpatterns = [
    path("analysis/image", views.ImageAnalysisView.as_view()),
    path("analysis/audio", views.AudioAnalysisView.as_view()),
    path("analysis/batch", views.BatchCreateView.as_view()),
    path("analysis/batch/<uuid:pk>", views.BatchDetailView.as_view()),
    path("analysis/batch/<uuid:pk>/files", views.BatchFileView.as_view()),
    path("analysis/batch/<uuid:pk>/start", views.BatchSealView.as_view()),
]
