from django.conf import settings
from django.db import models


class Quest(models.Model):
    class QuestType(models.TextChoices):
        DAILY = "daily", "Ежедневный"
        ONCE = "once", "Разовый"

    class EventType(models.TextChoices):
        DAILY_LOGIN = "daily_login", "Ежедневный визит"
        STREAK_3_DAYS = "streak_3_days", "Серия 3 дня подряд"
        CREATE_POST = "create_post", "Написать статью"
        CREATE_COMMENT = "create_comment", "Оставить комментарии"
        SEND_CHAT = "send_chat", "Сообщения в общий чат"

    title = models.CharField(max_length=100)
    description = models.CharField(max_length=240)
    quest_type = models.CharField(max_length=16, choices=QuestType.choices, default=QuestType.DAILY)
    event_type = models.CharField(max_length=24, choices=EventType.choices)
    target_count = models.PositiveIntegerField(default=1)
    reward_coins = models.PositiveIntegerField(default=10)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["quest_type", "id"]

    def __str__(self) -> str:
        return f"[{self.get_quest_type_display()}] {self.title} (+{self.reward_coins})"


class UserQuestProgress(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quest_progress",
    )
    quest = models.ForeignKey(Quest, on_delete=models.CASCADE, related_name="user_progress")
    period_date = models.DateField()
    progress = models.PositiveIntegerField(default=0)
    completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "quest", "period_date"],
                name="unique_user_quest_period",
            )
        ]


class CoinTransaction(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="coin_transactions",
    )
    amount = models.IntegerField()
    reason = models.CharField(max_length=140)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        sign = "+" if self.amount >= 0 else ""
        return f"{self.user}: {sign}{self.amount} ({self.reason})"
