from django.contrib import admin

from apps.chat.models import ChatMessage


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("room", "author", "short_text", "code_language", "is_deleted", "created_at")
    list_filter = ("room", "is_deleted", "code_language")

    @admin.display(description="Текст")
    def short_text(self, obj: ChatMessage) -> str:
        return (obj.text or obj.code_snippet)[:60]
