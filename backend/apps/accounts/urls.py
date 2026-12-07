from django.urls import path

from . import admin_views, views

urlpatterns = [
    path("csrf", views.CsrfView.as_view()),
    path("login", views.LoginView.as_view()),
    path("logout", views.LogoutView.as_view()),
    path("me", views.MeView.as_view()),
    path("password", views.PasswordChangeView.as_view()),
]

admin_urlpatterns = [
    path("users", admin_views.UsersView.as_view()),
    path("users/<uuid:user_id>", admin_views.UserDetailView.as_view()),
    path("users/<uuid:user_id>/password", admin_views.UserPasswordView.as_view()),
    path("system", admin_views.SystemView.as_view()),
]
