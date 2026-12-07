from django.urls import path

from . import views

urlpatterns = [
    path("analysis/image", views.ImageAnalysisView.as_view()),
    path("analysis/audio", views.AudioAnalysisView.as_view()),
]
