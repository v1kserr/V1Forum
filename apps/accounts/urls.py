from django.urls import path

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
    path("pin/<slug:slug>/", views.pin_post_view, name="pin_post"),
    path("follow/<str:username>/", views.toggle_follow_view, name="toggle_follow"),
    path("banned/", views.banned_view, name="banned"),
    path("u/<str:username>/", views.profile_view, name="profile"),
]
