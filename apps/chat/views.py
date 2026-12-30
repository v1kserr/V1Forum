from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render

from apps.chat.consumers import VALID_ROOMS
from apps.chat.models import ChatMessage
from apps.core.markdown_utils import ALLOWED_CODE_LANGUAGES

PAGE_SIZE = 60


def _resolve_room(raw_room: str) -> str:
    room = (raw_room or ChatMessage.Room.GENERAL).strip().lower()
    return room if room in VALID_ROOMS else ChatMessage.Room.GENERAL


def chat_room_view(request: HttpRequest) -> HttpResponse:
    room = _resolve_room(request.GET.get("room", ChatMessage.Room.GENERAL))
    fetched = list(
        ChatMessage.objects.filter(room=room, is_deleted=False)
        .select_related("author", "reply_to", "reply_to__author")
        .order_by("-id")[: PAGE_SIZE + 1]
    )
    has_more = len(fetched) > PAGE_SIZE
    recent_messages = fetched[:PAGE_SIZE]
    recent_messages.reverse()

    room_labels = dict(ChatMessage.Room.choices)
    return render(
        request,
        "chat/room.html",
        {
            "chat_messages": recent_messages,
            "has_more_history": has_more,
            "code_languages": ALLOWED_CODE_LANGUAGES,
            "rooms": ChatMessage.Room.choices,
            "active_room": room,
            "active_room_label": room_labels.get(room, "#общий"),
        },
    )


def chat_history_api(request: HttpRequest) -> JsonResponse:
    room = _resolve_room(request.GET.get("room", ChatMessage.Room.GENERAL))
    try:
        before_id = int(request.GET.get("before_id", "0"))
    except ValueError:
        return JsonResponse({"error": "Invalid before_id."}, status=400)

    qs = (
        ChatMessage.objects.filter(room=room, is_deleted=False)
        .select_related("author", "reply_to", "reply_to__author")
    )
    if before_id > 0:
        qs = qs.filter(id__lt=before_id)

    fetched = list(qs.order_by("-id")[:41])
    has_more = len(fetched) > 40
    batch = fetched[:40]
    batch.reverse()
    return JsonResponse(
        {
            "messages": [msg.to_payload() for msg in batch],
            "has_more": has_more,
        }
    )
