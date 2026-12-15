from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from apps.chat.models import ChatMessage
from apps.core.markdown_utils import ALLOWED_CODE_LANGUAGES


def chat_room_view(request: HttpRequest) -> HttpResponse:
    recent_messages = list(
        ChatMessage.objects.filter(is_deleted=False)
        .select_related("author")
        .order_by("-created_at")[:60]
    )
    recent_messages.reverse()
    return render(
        request,
        "chat/room.html",
        {
            "chat_messages": recent_messages,
            "code_languages": ALLOWED_CODE_LANGUAGES,
        },
    )
