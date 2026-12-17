from django.conf import settings
from django.db import models
from django.db.models import Q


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


class Report(models.Model):
    class TargetType(models.TextChoices):
        POST = "post", "Статья"
        COMMENT = "comment", "Комментарий"
        CHAT = "chat", "Сообщение чата"

    class Reason(models.TextChoices):
        SPAM = "spam", "Спам / реклама"
        ABUSE = "abuse", "Оскорбления"
        OFFTOPIC = "offtopic", "Оффтоп / мусор"
        SECURITY = "security", "Вредоносный код / фишинг"

    class Status(models.TextChoices):
        OPEN = "open", "Открыта"
        RESOLVED = "resolved", "Приняты меры"
        DISMISSED = "dismissed", "Отклонена"

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="filed_reports",
    )
    target_type = models.CharField(max_length=16, choices=TargetType.choices)
    target_id = models.PositiveIntegerField()
    reason = models.CharField(max_length=16, choices=Reason.choices, default=Reason.SPAM)
    details = models.CharField(max_length=240, blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN, db_index=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_reports",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["reporter", "target_type", "target_id"],
                condition=Q(status="open"),
                name="unique_open_report_per_user",
            )
        ]


class SpamRule(models.Model):
    phrase = models.CharField(max_length=80, unique=True)
    note = models.CharField(max_length=120, blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["phrase"]

    def __str__(self) -> str:
        return self.phrase
