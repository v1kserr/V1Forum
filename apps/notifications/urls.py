from django.urls import path

from apps.notifications import views

app_name = "notifications"

urlpatterns = [
    path("", views.notifications_list_view, name="list"),
    path("unread-count/", views.unread_count_api, name="unread_count"),
    path("<int:notif_id>/read/", views.mark_read_view, name="mark_read"),
    path("read-all/", views.mark_all_read_view, name="mark_all_read"),
]
