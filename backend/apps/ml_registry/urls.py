from django.urls import path

from . import views

urlpatterns = [
    path("ml/models", views.ModelsView.as_view()),
    path("ml/classify", views.ClassifyView.as_view()),
]
