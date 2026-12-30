from django.urls import path

from apps.core import views

app_name = "core"

urlpatterns = [
    path("", views.home_view, name="home"),
    path("about/", views.about_view, name="about"),
    path("search/", views.search_view, name="search"),
    path("api/search/", views.search_api, name="search_api"),
    path("api/markdown/preview/", views.markdown_preview_api, name="markdown_preview"),
    path("healthz/", views.healthz_view, name="healthz"),
]
