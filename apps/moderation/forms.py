from django import forms

from apps.gamification.models import Quest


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
