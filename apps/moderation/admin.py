from django.contrib import admin

from apps.moderation.models import ModerationLog, Report, SpamRule


@admin.register(ModerationLog)
class ModerationLogAdmin(admin.ModelAdmin):
    list_display = ("moderator", "action", "target_type", "target_id", "details", "created_at")
    list_filter = ("action", "target_type")


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("reporter", "target_type", "target_id", "reason", "status", "created_at")
    list_filter = ("target_type", "reason", "status")


@admin.register(SpamRule)
class SpamRuleAdmin(admin.ModelAdmin):
    list_display = ("phrase", "note", "is_active", "created_at")
    list_filter = ("is_active",)
