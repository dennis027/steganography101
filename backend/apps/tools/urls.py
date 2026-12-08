from django.urls import path

from . import views

urlpatterns = [
    path("tools/metadata", views.MetadataView.as_view()),
    path("tools/scrub", views.ScrubView.as_view()),
    path("tools/ela", views.ElaView.as_view()),
    path("tools/bitplane", views.BitPlaneView.as_view()),
    path("tools/hidden", views.HiddenDataView.as_view()),
    path("tools/carve", views.CarveView.as_view()),
    path("tools/diff", views.DiffView.as_view()),
    path("tools/profile", views.ProfileView.as_view()),
    path("tools/jpeg", views.JpegView.as_view()),
    path("tools/spectrogram", views.SpectrogramView.as_view()),
    path("stego/text/embed", views.TextEmbedView.as_view()),
    path("stego/text/extract", views.TextExtractView.as_view()),
]
