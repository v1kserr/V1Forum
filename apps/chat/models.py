from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.markdown_utils import ALLOWED_LANGUAGE_KEYS, highlight_code_snippet


class ChatMessage(models.Model):
    class Room(models.TextChoices):
        GENERAL = "general", "#общий"
        BACKEND = "backend", "#backend"
        SECURITY = "security", "#security"
        HELP = "help", "#помощь"

    room = models.CharField(
        max_length=16,
        choices=Room.choices,
        default=Room.GENERAL,
        db_index=True,
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_messages",
    )
    reply_to = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="replies",
    )
    text = models.TextField(max_length=1500, blank=True, default="")
    code_snippet = models.TextField(max_length=4000, blank=True, default="")
    code_language = models.CharField(max_length=24, default="plaintext")
    code_html = models.TextField(editable=False, blank=True, default="")
    is_deleted = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at"]

    def save(self, *args, **kwargs) -> None:
        if self.code_language not in ALLOWED_LANGUAGE_KEYS:
            self.code_language = "plaintext"
        if self.code_snippet.strip():
            self.code_html = highlight_code_snippet(self.code_snippet, self.code_language)
        else:
            self.code_html = ""
        super().save(*args, **kwargs)

    def reply_preview(self):
        if self.reply_to_id and self.reply_to and not self.reply_to.is_deleted:
            excerpt = (self.reply_to.text or "[Фрагмент кода]")[:90]
            return {
                "id": self.reply_to_id,
                "username": self.reply_to.author.username,
                "excerpt": excerpt,
            }
        return None

    def to_payload(self) -> dict:
        user = self.author
        local_dt = timezone.localtime(self.created_at)
        return {
            "id": self.id,
            "room": self.room,
            "username": user.username,
            "avatar_url": user.effective_avatar_url,
            "role": user.role,
            "is_mod": user.is_moderator_or_admin,
            "is_premium": user.is_premium_active,
            "badge": user.active_badge_label,
            "custom_status": user.active_custom_status,
            "status_color_class": user.active_status_color_class,
            "highlight_class": user.active_highlight_class,
            "text": self.text,
            "code_html": self.code_html,
            "code_language": self.code_language if self.code_html else "",
            "reply_to": self.reply_preview(),
            "created_at": local_dt.strftime("%H:%M"),
        }

    def __str__(self) -> str:
        return f"[{self.room} {self.created_at:%H:%M}] {self.author}: {self.text[:40]}"
