from django.urls import path

from . import presets, views
from .dashboard import DashboardView

urlpatterns = [
    path("dashboard", DashboardView.as_view()),
    path("algorithms", views.AlgorithmsView.as_view()),
    path("stego/image/capacity", views.CapacityView.as_view()),
    path("stego/image/embed", views.EmbedView.as_view()),
    path("stego/image/extract", views.ExtractView.as_view()),
    path("stego/image/compare", views.CompareView.as_view()),
    path("stego/image/robustness", views.RobustnessView.as_view()),
    path("stego/robustness/options", views.AttacksView.as_view()),
    path("stego/audio/capacity", views.AudioCapacityView.as_view()),
    path("stego/audio/embed", views.AudioEmbedView.as_view()),
    path("stego/audio/extract", views.AudioExtractView.as_view()),
    path("stego/video/capacity", views.VideoCapacityView.as_view()),
    path("stego/video/embed", views.VideoEmbedView.as_view()),
    path("stego/video/extract", views.VideoExtractView.as_view()),
    path("presets", presets.PresetsView.as_view()),
    path("presets/<uuid:pk>", presets.PresetDetailView.as_view()),
    path("operations", views.OperationListView.as_view()),
    path("operations/export.csv", views.OperationExportView.as_view()),
    path("operations/<uuid:operation_id>", views.OperationDetailView.as_view()),
]
