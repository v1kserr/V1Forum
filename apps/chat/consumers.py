import json
from typing import Any, Dict

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.utils import timezone

from apps.chat.models import ChatMessage
from apps.core.markdown_utils import ALLOWED_LANGUAGE_KEYS
from apps.core.ratelimit import check_rate_limit


class GlobalChatConsumer(AsyncWebsocketConsumer):
    GROUP_NAME = "global_chat"
    MAX_PAYLOAD_BYTES = 10000
    MAX_TEXT_LEN = 1500
    MAX_CODE_LEN = 4000

    async def connect(self) -> None:
        user = self.scope.get("user")
        if user and user.is_authenticated:
            is_banned = await self._is_user_banned(user.pk)
            if is_banned:
                await self.close(code=4003)
                return

        await self.channel_layer.group_add(self.GROUP_NAME, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code: int) -> None:
        await self.channel_layer.group_discard(self.GROUP_NAME, self.channel_name)

    async def receive(self, text_data: str | None = None, bytes_data: bytes | None = None) -> None:
        if not text_data or len(text_data.encode("utf-8")) > self.MAX_PAYLOAD_BYTES:
            await self._send_error("Сообщение превышает допустимый размер.")
            return

        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self._send_error("Войдите в аккаунт, чтобы писать в общий чат.")
            return

        if await self._is_user_banned(user.pk):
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

        serialized = await self._create_message(user.pk, raw_text, raw_code, code_lang)
        await self.channel_layer.group_send(
            self.GROUP_NAME,
            {
                "type": "chat.message",
                "message": serialized,
            },
        )

    async def chat_message(self, event: Dict[str, Any]) -> None:
        await self.send(text_data=json.dumps({"type": "message", "data": event["message"]}))

    async def chat_delete(self, event: Dict[str, Any]) -> None:
        await self.send(text_data=json.dumps({"type": "delete", "message_id": event["message_id"]}))

    async def _send_error(self, message: str) -> None:
        await self.send(text_data=json.dumps({"type": "error", "message": message}))

    async def _handle_delete(self, user_id: int, message_id: Any) -> None:
        try:
            msg_id = int(message_id)
        except (TypeError, ValueError):
            await self._send_error("Некорректный ID сообщения.")
            return
        deleted = await self._soft_delete_message(user_id, msg_id)
        if deleted:
            await self.channel_layer.group_send(
                self.GROUP_NAME,
                {"type": "chat.delete", "message_id": msg_id},
            )
        else:
            await self._send_error("Недостаточно прав или сообщение не найдено.")

    @database_sync_to_async
    def _is_user_banned(self, user_id: int) -> bool:
        from apps.accounts.models import User

        return User.objects.filter(pk=user_id, is_banned=True).exists()

    @database_sync_to_async
    def _create_message(self, user_id: int, text: str, code_snippet: str, code_language: str) -> Dict[str, Any]:
        from apps.accounts.models import User
        from apps.gamification.services import QuestEngine

        user = User.objects.get(pk=user_id)
        msg = ChatMessage.objects.create(
            author=user,
            text=text,
            code_snippet=code_snippet,
            code_language=code_language,
        )
        QuestEngine.record_event(user, "send_chat")
        local_dt = timezone.localtime(msg.created_at)
        return {
            "id": msg.id,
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
    def _soft_delete_message(self, user_id: int, msg_id: int) -> bool:
        from apps.accounts.models import User

        user = User.objects.filter(pk=user_id).first()
        if not user:
            return False
        msg = ChatMessage.objects.filter(pk=msg_id, is_deleted=False).first()
        if not msg:
            return False
        if msg.author_id != user.id and not user.is_moderator_or_admin:
            return False
        msg.is_deleted = True
        msg.save(update_fields=["is_deleted"])
        return True
