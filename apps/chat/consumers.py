import json
from typing import Any, Dict

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.utils import timezone

from apps.chat.models import ChatMessage
from apps.core.markdown_utils import ALLOWED_LANGUAGE_KEYS
from apps.core.ratelimit import check_rate_limit

VALID_ROOMS = {choice[0] for choice in ChatMessage.Room.choices}


class GlobalChatConsumer(AsyncWebsocketConsumer):
    MAX_PAYLOAD_BYTES = 10000
    MAX_TEXT_LEN = 1500
    MAX_CODE_LEN = 4000
    _ONLINE_BY_ROOM: Dict[str, Dict[str, Dict[str, Any]]] = {}

    async def connect(self) -> None:
        raw_room = self.scope.get("url_route", {}).get("kwargs", {}).get("room", "general")
        room = "general" if raw_room == "global" else raw_room
        if room not in VALID_ROOMS:
            await self.close(code=4004)
            return

        self.room = room
        self.group_name = f"chat_{room}"

        user = self.scope.get("user")
        entry: Dict[str, Any] = {"user_id": None, "username": None, "hidden": False}
        if user and user.is_authenticated:
            state = await self._get_user_state(user.pk)
            if state["banned"]:
                await self.close(code=4003)
                return
            entry = {
                "user_id": user.pk,
                "username": state["username"],
                "hidden": state["hide_online"],
            }

        self._ONLINE_BY_ROOM.setdefault(self.room, {})[self.channel_name] = entry
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
        await self._broadcast_presence()

    async def disconnect(self, close_code: int) -> None:
        room = getattr(self, "room", None)
        group_name = getattr(self, "group_name", None)
        if room and room in self._ONLINE_BY_ROOM:
            self._ONLINE_BY_ROOM[room].pop(self.channel_name, None)
        if group_name:
            await self.channel_layer.group_discard(group_name, self.channel_name)
            await self._broadcast_presence()

    async def receive(self, text_data: str | None = None, bytes_data: bytes | None = None) -> None:
        if not text_data or len(text_data.encode("utf-8")) > self.MAX_PAYLOAD_BYTES:
            await self._send_error("Сообщение превышает допустимый размер.")
            return

        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self._send_error("Войдите в аккаунт, чтобы писать в чат.")
            return

        state = await self._get_user_state(user.pk)
        if state["banned"]:
            await self._send_error("Ваш аккаунт заблокирован.")
            await self.close(code=4003)
            return

        allowed, _, retry_after = check_rate_limit("ws_chat", str(user.pk), limit=5, window_seconds=10)
        if not allowed:
            await self._send_error(f"Слишком быстрая отправка. Подождите {retry_after} сек.")
            return

        try:
            payload = json.loads(text_data)
        except json.JSONDecodeError:
            await self._send_error("Некорректный формат данных.")
            return

        if not isinstance(payload, dict):
            await self._send_error("Некорректный формат сообщения.")
            return

        action = payload.get("action", "message")
        if action == "delete":
            await self._handle_delete(user.pk, payload.get("message_id"))
            return

        raw_text = str(payload.get("text", "")).strip()
        raw_code = str(payload.get("code_snippet", "")).strip("\n\r")
        code_lang = str(payload.get("code_language", "plaintext")).strip().lower()

        if len(raw_text) > self.MAX_TEXT_LEN:
            await self._send_error(f"Текст сообщения не должен превышать {self.MAX_TEXT_LEN} символов.")
            return
        if len(raw_code) > self.MAX_CODE_LEN:
            await self._send_error(f"Фрагмент кода не должен превышать {self.MAX_CODE_LEN} символов.")
            return
        if not raw_text and not raw_code:
            await self._send_error("Введите текст или фрагмент кода.")
            return
        if code_lang not in ALLOWED_LANGUAGE_KEYS:
            code_lang = "plaintext"

        spam_ok, spam_err = await self._check_spam(user.pk, f"{raw_text} {raw_code}")
        if not spam_ok:
            await self._send_error(spam_err)
            return

        serialized = await self._create_message(user.pk, self.room, raw_text, raw_code, code_lang)
        await self.channel_layer.group_send(
            self.group_name,
            {
                "type": "chat.message",
                "message": serialized,
            },
        )

    async def chat_message(self, event: Dict[str, Any]) -> None:
        await self.send(text_data=json.dumps({"type": "message", "data": event["message"]}))

    async def chat_delete(self, event: Dict[str, Any]) -> None:
        await self.send(text_data=json.dumps({"type": "delete", "message_id": event["message_id"]}))

    async def chat_presence(self, event: Dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {
                    "type": "presence",
                    "online_count": event["online_count"],
                    "online_users": event["online_users"],
                }
            )
        )

    async def _broadcast_presence(self) -> None:
        room_map = self._ONLINE_BY_ROOM.get(self.room, {})
        visible_names = sorted(
            {
                info["username"]
                for info in room_map.values()
                if info["username"] and not info["hidden"]
            }
        )
        unique_ids = {
            info["user_id"] if info["user_id"] else ch
            for ch, info in room_map.items()
        }
        await self.channel_layer.group_send(
            self.group_name,
            {
                "type": "chat.presence",
                "online_count": len(unique_ids),
                "online_users": visible_names[:20],
            },
        )

    async def _send_error(self, message: str) -> None:
        await self.send(text_data=json.dumps({"type": "error", "message": message}))

    async def _handle_delete(self, user_id: int, message_id: Any) -> None:
        try:
            msg_id = int(message_id)
        except (TypeError, ValueError):
            await self._send_error("Некорректный ID сообщения.")
            return
        deleted = await self._soft_delete_message(user_id, self.room, msg_id)
        if deleted:
            await self.channel_layer.group_send(
                self.group_name,
                {"type": "chat.delete", "message_id": msg_id},
            )
        else:
            await self._send_error("Недостаточно прав или сообщение не найдено.")

    @database_sync_to_async
    def _get_user_state(self, user_id: int) -> Dict[str, Any]:
        from apps.accounts.models import User

        user = User.objects.filter(pk=user_id).first()
        if not user:
            return {"banned": True, "username": "", "hide_online": True}
        return {
            "banned": user.is_currently_banned,
            "username": user.username,
            "hide_online": user.hide_online_status,
        }

    @database_sync_to_async
    def _check_spam(self, user_id: int, text: str) -> tuple[bool, str]:
        from apps.accounts.models import User
        from apps.moderation.antispam import check_content_for_spam

        user = User.objects.filter(pk=user_id).first()
        if not user:
            return False, "Пользователь не найден."
        return check_content_for_spam(user, text, context="chat")

    @database_sync_to_async
    def _create_message(self, user_id: int, room: str, text: str, code_snippet: str, code_language: str) -> Dict[str, Any]:
        from apps.accounts.models import User
        from apps.gamification.services import QuestEngine
        from apps.notifications.services import NotificationService

        user = User.objects.get(pk=user_id)
        msg = ChatMessage.objects.create(
            room=room,
            author=user,
            text=text,
            code_snippet=code_snippet,
            code_language=code_language,
        )
        QuestEngine.record_event(user, "send_chat")
        if text:
            NotificationService.notify_mentions(
                actor=user,
                text=text,
                url=f"/chat/?room={room}",
                context_label=f"в канале #{room}",
            )
        local_dt = timezone.localtime(msg.created_at)
        return {
            "id": msg.id,
            "room": msg.room,
            "username": user.username,
            "avatar_url": user.effective_avatar_url,
            "role": user.role,
            "is_mod": user.is_moderator_or_admin,
            "is_premium": user.is_premium_active,
            "badge": user.active_badge_label,
            "custom_status": user.active_custom_status,
            "status_color_class": user.active_status_color_class,
            "highlight_class": user.active_highlight_class,
            "text": msg.text,
            "code_html": msg.code_html,
            "code_language": msg.code_language if msg.code_html else "",
            "created_at": local_dt.strftime("%H:%M"),
        }

    @database_sync_to_async
    def _soft_delete_message(self, user_id: int, room: str, msg_id: int) -> bool:
        from apps.accounts.models import User

        user = User.objects.filter(pk=user_id).first()
        if not user:
            return False
        msg = ChatMessage.objects.filter(pk=msg_id, room=room, is_deleted=False).first()
        if not msg:
            return False
        if msg.author_id != user.id and not user.is_moderator_or_admin:
            return False
        msg.is_deleted = True
        msg.save(update_fields=["is_deleted"])
        return True
