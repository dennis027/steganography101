from django.urls import path

from . import account_views as acc
from . import admin_views, views
from .onboarding import OnboardingView

urlpatterns = [
    path("csrf", views.CsrfView.as_view()),
    path("login", views.LoginView.as_view()),
    path("login/verify", views.LoginVerifyView.as_view()),
    path("logout", views.LogoutView.as_view()),
    path("me", views.MeView.as_view()),
    path("onboarding", OnboardingView.as_view()),
    path("password", views.PasswordChangeView.as_view()),
    path("sessions", acc.SessionsView.as_view()),
    path("sessions/revoke-others", acc.SessionsRevokeOthersView.as_view()),
    path("sessions/<int:pk>", acc.SessionDetailView.as_view()),
    path("2fa", acc.TwoFactorView.as_view()),
    path("2fa/setup", acc.TwoFactorSetupView.as_view()),
    path("2fa/confirm", acc.TwoFactorConfirmView.as_view()),
    path("2fa/disable", acc.TwoFactorDisableView.as_view()),
    path("2fa/recovery-codes", acc.RecoveryCodesView.as_view()),
    path("signins", acc.SignInActivityView.as_view()),
    path("devices/<int:pk>", acc.DeviceDetailView.as_view()),
    path("tokens", acc.TokensView.as_view()),
    path("tokens/<uuid:pk>", acc.TokenDetailView.as_view()),
]

admin_urlpatterns = [
    path("users", admin_views.UsersView.as_view()),
    path("users/<uuid:user_id>", admin_views.UserDetailView.as_view()),
    path("users/<uuid:user_id>/password", admin_views.UserPasswordView.as_view()),
    path("users/<uuid:user_id>/reset-2fa", admin_views.UserResetTwoFactorView.as_view()),
    path("system", admin_views.SystemView.as_view()),
    path("health", admin_views.HealthView.as_view()),
]
