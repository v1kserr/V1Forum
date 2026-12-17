from django.conf import settings
from django.db import models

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

    def __str__(self) -> str:
        return f"[{self.room} {self.created_at:%H:%M}] {self.author}: {self.text[:40]}"
