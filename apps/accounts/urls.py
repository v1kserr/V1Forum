from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from apps.accounts import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register_view, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("google/login/", views.google_login_view, name="google_login"),
    path("google/link/", views.google_link_view, name="google_link"),
    path("google/unlink/", views.google_unlink_view, name="google_unlink"),
    path("google/callback/", views.google_callback_view, name="google_callback"),
    path("settings/", views.settings_view, name="settings"),
    path("sessions/logout-others/", views.logout_other_sessions_view, name="logout_others"),
    path("export/", views.export_my_data_view, name="export_data"),
    path("password-reset/", views.RateLimitedPasswordResetView.as_view(), name="password_reset"),
    path(
        "password-reset/done/",
        auth_views.PasswordResetDoneView.as_view(template_name="accounts/password_reset_done.html"),
        name="password_reset_done",
    ),
    path(
        "reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
            success_url=reverse_lazy("accounts:password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "reset/done/",
        auth_views.PasswordResetCompleteView.as_view(template_name="accounts/password_reset_complete.html"),
        name="password_reset_complete",
    ),
    path("pin/<slug:slug>/", views.pin_post_view, name="pin_post"),
    path("follow/<str:username>/", views.toggle_follow_view, name="toggle_follow"),
    path("banned/", views.banned_view, name="banned"),
    path("u/<str:username>/", views.profile_view, name="profile"),
]
