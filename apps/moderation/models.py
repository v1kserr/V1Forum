from django.conf import settings
from django.db import models


class ModerationLog(models.Model):
    moderator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="moderation_actions",
    )
    action = models.CharField(max_length=40)
    target_type = models.CharField(max_length=32)
    target_id = models.PositiveIntegerField()
    details = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.moderator}: {self.action} ({self.target_type}#{self.target_id})"
