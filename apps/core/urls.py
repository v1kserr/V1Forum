from django.urls import path

from apps.core import views

app_name = "core"

urlpatterns = [
    path("", views.home_view, name="home"),
    path("about/", views.about_view, name="about"),
    path("api/markdown/preview/", views.markdown_preview_api, name="markdown_preview"),
]
