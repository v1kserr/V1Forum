from django import forms

from apps.core.models import SitePage
from apps.gamification.models import Quest
from apps.moderation.models import SpamRule


class QuestManageForm(forms.ModelForm):
    class Meta:
        model = Quest
        fields = ("title", "description", "quest_type", "event_type", "target_count", "reward_coins", "is_active")
        labels = {
            "title": "Название квеста",
            "description": "Описание",
            "quest_type": "Тип",
            "event_type": "Триггер события",
            "target_count": "Цель (раз)",
            "reward_coins": "Награда (монет)",
            "is_active": "Активен",
        }
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Например: Еженедельный разбор"}),
            "description": forms.TextInput(attrs={"placeholder": "Краткое условие выполнения"}),
        }

    def clean_target_count(self) -> int:
        val = self.cleaned_data["target_count"]
        if val < 1 or val > 1000:
            raise forms.ValidationError("Цель должна быть от 1 до 1000.")
        return val

    def clean_reward_coins(self) -> int:
        val = self.cleaned_data["reward_coins"]
        if val < 1 or val > 100000:
            raise forms.ValidationError("Награда должна быть от 1 до 100000.")
        return val


class SpamRuleForm(forms.ModelForm):
    class Meta:
        model = SpamRule
        fields = ("phrase", "note")
        labels = {
            "phrase": "Стоп-фраза или домен",
            "note": "Комментарий",
        }
        widgets = {
            "phrase": forms.TextInput(attrs={"placeholder": "Например: casino-bonus"}),
            "note": forms.TextInput(attrs={"placeholder": "Причина блокировки"}),
        }

    def clean_phrase(self) -> str:
        val = self.cleaned_data["phrase"].strip().lower()
        if len(val) < 3:
            raise forms.ValidationError("Фраза должна содержать минимум 3 символа.")
        return val


class SitePageForm(forms.ModelForm):
    class Meta:
        model = SitePage
        fields = (
            "hero_kicker",
            "hero_title",
            "hero_subtitle",
            "extra_title",
            "extra_markdown",
            "rules_markdown",
        )
        labels = {
            "hero_kicker": "Надзаголовок (Kicker)",
            "hero_title": "Главный заголовок",
            "hero_subtitle": "Подзаголовок / описание",
            "extra_title": "Заголовок доп. блока",
            "extra_markdown": "Текст доп. блока (Markdown)",
            "rules_markdown": "Блок правил (Markdown)",
        }
        widgets = {
            "hero_subtitle": forms.Textarea(attrs={"rows": 3}),
            "extra_markdown": forms.Textarea(attrs={"rows": 4}),
            "rules_markdown": forms.Textarea(attrs={"rows": 4}),
        }
