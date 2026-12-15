from django.contrib import admin

from apps.moderation.models import ModerationLog


@admin.register(ModerationLog)
class ModerationLogAdmin(admin.ModelAdmin):
    list_display = ("moderator", "action", "target_type", "target_id", "details", "created_at")
    list_filter = ("action", "target_type")
