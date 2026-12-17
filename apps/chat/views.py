from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from apps.chat.consumers import VALID_ROOMS
from apps.chat.models import ChatMessage
from apps.core.markdown_utils import ALLOWED_CODE_LANGUAGES


def chat_room_view(request: HttpRequest) -> HttpResponse:
    room = request.GET.get("room", ChatMessage.Room.GENERAL).strip().lower()
    if room not in VALID_ROOMS:
        room = ChatMessage.Room.GENERAL

    recent_messages = list(
        ChatMessage.objects.filter(room=room, is_deleted=False)
        .select_related("author")
        .order_by("-created_at")[:60]
    )
    recent_messages.reverse()

    room_labels = dict(ChatMessage.Room.choices)
    return render(
        request,
        "chat/room.html",
        {
            "chat_messages": recent_messages,
            "code_languages": ALLOWED_CODE_LANGUAGES,
            "rooms": ChatMessage.Room.choices,
            "active_room": room,
            "active_room_label": room_labels.get(room, "#общий"),
        },
    )
