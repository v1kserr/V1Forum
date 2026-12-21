from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

username_validator = RegexValidator(
    regex=r"^[a-zA-Z0-9_]{3,24}$",
    message="Имя пользователя может содержать только латинские буквы, цифры и '_' (3–24 символа).",
)


class User(AbstractUser):
    class Role(models.TextChoices):
        MEMBER = "member", "Участник"
        MODERATOR = "moderator", "Модератор"
        ADMIN = "admin", "Администратор"

    class PremiumBadge(models.TextChoices):
        NONE = "none", "Без бейджа"
        FROST = "frost", "❄ FROST"
        ICE = "ice", "▲ ICE"
        CORE = "core", "◈ CORE"
        ROOT = "root", "# ROOT"
        DEV = "dev", "</> DEV"
        SEC = "sec", "[SEC]"
        ZERO = "zero", "0x01"

    class PremiumFrame(models.TextChoices):
        DEFAULT = "default", "Базовая (1px)"
        ICE_EDGE = "ice_edge", "Ледяная грань"
        DOUBLE = "double", "Двойная рамка"
        DASHED = "dashed", "Пунктир-сетка"

    class StatusColor(models.TextChoices):
        MUTED = "muted", "Серый бетон"
        ICE = "ice", "Ледяной голубой"
        FROST = "frost", "Иней"
        STEEL = "steel", "Холодная сталь"
        CHALK = "chalk", "Мелово-белый"

    class HighlightStyle(models.TextChoices):
        NONE = "none", "Без выделения"
        ICE = "ice", "Ледяная грань"
        GRAPHITE_EDGE = "graphite_edge", "Двойной контур"
        GRID = "grid", "Индустриальный блок"

    class RecommendationMode(models.TextChoices):
        BALANCED = "balanced", "Сбалансированные (теги + популярное)"
        TAGS_ONLY = "tags_only", "Только по моим тегам"
        POPULAR = "popular", "Сначала популярные"
        FRESH = "fresh", "Сначала свежие"

    class ThemeChoice(models.TextChoices):
        DARK = "dark", "Тёмная зимняя"
        LIGHT = "light", "Светлая снежная"
        SLATE = "slate", "Сланцевая мягкая"

    class LayoutStyle(models.TextChoices):
        BENTO = "bento", "Моноблочная (Bento)"
        CLASSIC = "classic", "Обычная (Классическая)"

    username = models.CharField(
        max_length=24,
        unique=True,
        validators=[username_validator],
    )
    email = models.EmailField(unique=True)
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.MEMBER)
    display_name = models.CharField(max_length=50, blank=True, default="")
    location = models.CharField(max_length=60, blank=True, default="")
    github_url = models.URLField(max_length=200, blank=True, default="")
    website_url = models.URLField(max_length=200, blank=True, default="")
    bio = models.CharField(max_length=280, blank=True, default="")
    coins = models.PositiveIntegerField(default=0)

    # OAuth, Avatar & Preferences
    google_sub = models.CharField(max_length=64, unique=True, null=True, blank=True)
    avatar = models.ImageField(upload_to="avatars/", null=True, blank=True)
    avatar_url = models.URLField(max_length=500, blank=True, default="")
    snow_enabled = models.BooleanField(default=True)
    theme_choice = models.CharField(
        max_length=16,
        choices=ThemeChoice.choices,
        default=ThemeChoice.DARK,
    )
    layout_style = models.CharField(
        max_length=16,
        choices=LayoutStyle.choices,
        default=LayoutStyle.BENTO,
    )
    # Privacy settings
    is_profile_private = models.BooleanField(default=False)
    hide_online_status = models.BooleanField(default=False)
    show_email_public = models.BooleanField(default=False)
    allow_mentions = models.BooleanField(default=True)
    allow_follows = models.BooleanField(default=True)

    preferred_tags = models.ManyToManyField(
        "blog.Tag",
        blank=True,
        related_name="subscribed_users",
    )
    recommendation_mode = models.CharField(
        max_length=16,
        choices=RecommendationMode.choices,
        default=RecommendationMode.BALANCED,
    )

    # Premium & customization
    premium_until = models.DateTimeField(null=True, blank=True)
    premium_badge = models.CharField(
        max_length=16, choices=PremiumBadge.choices, default=PremiumBadge.NONE
    )
    premium_frame = models.CharField(
        max_length=16, choices=PremiumFrame.choices, default=PremiumFrame.DEFAULT
    )
    custom_status = models.CharField(max_length=60, blank=True, default="")
    status_color = models.CharField(
        max_length=16, choices=StatusColor.choices, default=StatusColor.MUTED
    )
    highlight_style = models.CharField(
        max_length=16, choices=HighlightStyle.choices, default=HighlightStyle.NONE
    )
    pinned_post = models.ForeignKey(
        "blog.Post",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pinned_by_users",
    )

    # Moderation & streaks
    is_banned = models.BooleanField(default=False)
    ban_reason = models.CharField(max_length=200, blank=True, default="")
    banned_until = models.DateTimeField(null=True, blank=True)
    muted_until = models.DateTimeField(null=True, blank=True)
    has_legend_badge = models.BooleanField(default=False)
    streak_days = models.PositiveIntegerField(default=0)
    last_visit_date = models.DateField(null=True, blank=True)

    @property
    def is_premium_active(self) -> bool:
        return bool(self.is_admin_access or (self.premium_until and self.premium_until > timezone.now()))

    @property
    def effective_avatar_url(self) -> str:
        if self.avatar:
            return self.avatar.url
        if self.avatar_url and self.avatar_url.startswith("https://lh3.googleusercontent.com/"):
            return self.avatar_url
        return ""

    @property
    def is_admin_access(self) -> bool:
        return bool(self.is_superuser or self.role == self.Role.ADMIN)

    @property
    def is_moderator_or_admin(self) -> bool:
        return bool(
            self.is_superuser
            or self.is_staff
            or self.role in (self.Role.MODERATOR, self.Role.ADMIN)
        )

    @property
    def is_currently_banned(self) -> bool:
        if not self.is_banned:
            return False
        if self.banned_until and self.banned_until <= timezone.now():
            return False
        return True

    @property
    def is_currently_muted(self) -> bool:
        return bool(self.muted_until and self.muted_until > timezone.now())

    @property
    def active_badge_label(self) -> str:
        if self.is_premium_active and self.premium_badge != self.PremiumBadge.NONE:
            return self.get_premium_badge_display()
        if self.has_legend_badge:
            return "❄ LEGEND"
        return ""

    @property
    def active_frame_class(self) -> str:
        if not self.is_premium_active:
            return "frame-default"
        return f"frame-{self.premium_frame}"

    @property
    def active_highlight_class(self) -> str:
        if not self.is_premium_active or self.highlight_style == self.HighlightStyle.NONE:
            return ""
        return f"hl-{self.highlight_style}"

    @property
    def active_custom_status(self) -> str:
        if not self.is_premium_active:
            return ""
        return self.custom_status

    @property
    def active_status_color_class(self) -> str:
        if not self.is_premium_active:
            return "status-muted"
        return f"status-{self.status_color}"

    @property
    def active_pinned_post(self):
        if not self.is_premium_active or not self.pinned_post or self.pinned_post.is_hidden:
            return None
        return self.pinned_post

    def __str__(self) -> str:
        return self.username


class UserFollow(models.Model):
    follower = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="following_relations",
    )
    following = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="follower_relations",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["follower", "following"], name="unique_user_follow"),
            models.CheckConstraint(
                condition=~models.Q(follower=models.F("following")),
                name="prevent_self_follow",
            ),
        ]


class LoginAuditLog(models.Model):
    class Method(models.TextChoices):
        PASSWORD = "password", "Пароль"
        GOOGLE = "google", "Google OAuth"

    class Status(models.TextChoices):
        SUCCESS = "success", "Успешно"
        FAILED = "failed", "Ошибка"
        BLOCKED = "blocked", "Заблокирован"

    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="login_audits",
    )
    username_attempted = models.CharField(max_length=64, db_index=True)
    ip_address = models.CharField(max_length=64, default="unknown")
    user_agent = models.CharField(max_length=255, blank=True, default="")
    method = models.CharField(max_length=16, choices=Method.choices, default=Method.PASSWORD)
    status = models.CharField(max_length=16, choices=Status.choices, db_index=True)
    reason = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.username_attempted} ({self.status}) @ {self.ip_address}"
