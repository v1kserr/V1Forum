from django.contrib import admin

from apps.gamification.models import CoinTransaction, Quest, UserQuestProgress


@admin.register(Quest)
class QuestAdmin(admin.ModelAdmin):
    list_display = ("title", "quest_type", "event_type", "target_count", "reward_coins", "is_active")
    list_filter = ("quest_type", "event_type", "is_active")


@admin.register(CoinTransaction)
class CoinTransactionAdmin(admin.ModelAdmin):
    list_display = ("user", "amount", "reason", "created_at")
    search_fields = ("user__username", "reason")


admin.site.register(UserQuestProgress)
