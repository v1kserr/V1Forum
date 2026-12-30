from django.urls import path

from apps.chat import views

app_name = "chat"

urlpatterns = [
    path("", views.chat_room_view, name="room"),
    path("history/", views.chat_history_api, name="history"),
]
