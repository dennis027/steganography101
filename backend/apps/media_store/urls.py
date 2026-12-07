from django.urls import path

from . import views

urlpatterns = [
    path("files/<uuid:file_id>", views.file_detail),
    path("files/<uuid:file_id>/download", views.file_download),
]
