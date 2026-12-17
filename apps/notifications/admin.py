from django.contrib import admin

from apps.notifications.models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("recipient", "actor", "notif_type", "title", "is_read", "created_at")
    list_filter = ("notif_type", "is_read")
