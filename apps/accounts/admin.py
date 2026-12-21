from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import LoginAuditLog, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "role", "coins", "premium_until", "is_banned", "streak_days")
    list_filter = ("role", "is_banned", "is_staff")
    search_fields = ("username", "email")
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "Профиль и геймификация",
            {
                "fields": (
                    "role",
                    "bio",
                    "coins",
                    "streak_days",
                    "last_visit_date",
                    "premium_until",
                    "premium_badge",
                    "premium_frame",
                    "custom_status",
                    "status_color",
                    "highlight_style",
                    "pinned_post",
                    "google_sub",
                    "avatar_url",
                    "snow_enabled",
                    "is_banned",
                    "ban_reason",
                )
            },
        ),
    )


@admin.register(LoginAuditLog)
class LoginAuditLogAdmin(admin.ModelAdmin):
    list_display = ("username_attempted", "method", "status", "ip_address", "created_at")
    list_filter = ("method", "status")
    search_fields = ("username_attempted", "ip_address", "user_agent")
