from django.conf import settings
from django.db import models


class Notification(models.Model):
    class NotifType(models.TextChoices):
        REPLY = "reply", "Ответ"
        MENTION = "mention", "Упоминание"
        LIKE = "like", "Лайк"
        SOLUTION = "solution", "Решение"
        MOD = "mod", "Модерация"
        SYSTEM = "system", "Система"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sent_notifications",
    )
    notif_type = models.CharField(max_length=16, choices=NotifType.choices, default=NotifType.SYSTEM)
    title = models.CharField(max_length=160)
    url = models.CharField(max_length=255, blank=True, default="")
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs) -> None:
        if self.url and not self.url.startswith("/"):
            self.url = ""
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"-> {self.recipient}: {self.title}"
