from django.contrib import admin

from apps.core.models import SiteBanner


@admin.register(SiteBanner)
class SiteBannerAdmin(admin.ModelAdmin):
    list_display = ("message", "url", "is_active", "updated_at")
    list_filter = ("is_active",)
