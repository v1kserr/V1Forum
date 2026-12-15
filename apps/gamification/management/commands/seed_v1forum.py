from django.core.management.base import BaseCommand

from apps.gamification.models import Quest

DEFAULT_QUESTS = [
    {
        "title": "Ежедневный чек-ин",
        "description": "Зайдите на платформу v1forum сегодня и отметьтесь в системе.",
        "quest_type": Quest.QuestType.DAILY,
        "event_type": Quest.EventType.DAILY_LOGIN,
        "target_count": 1,
        "reward_coins": 15,
    },
    {
        "title": "Голос в общем чате",
        "description": "Отправьте 3 сообщения или фрагмента кода в общий реалтайм-чат.",
        "quest_type": Quest.QuestType.DAILY,
        "event_type": Quest.EventType.SEND_CHAT,
        "target_count": 3,
        "reward_coins": 25,
    },
    {
        "title": "Активный комментатор",
        "description": "Оставьте 5 осмысленных комментариев под статьями участников.",
        "quest_type": Quest.QuestType.DAILY,
        "event_type": Quest.EventType.CREATE_COMMENT,
        "target_count": 5,
        "reward_coins": 40,
    },
    {
        "title": "Первая публикация",
        "description": "Напишите и опубликуйте вашу первую статью в формате Markdown.",
        "quest_type": Quest.QuestType.ONCE,
        "event_type": Quest.EventType.CREATE_POST,
        "target_count": 1,
        "reward_coins": 80,
    },
    {
        "title": "Серия: 3 дня подряд",
        "description": "Заходите на платформу 3 дня подряд без пропусков.",
        "quest_type": Quest.QuestType.ONCE,
        "event_type": Quest.EventType.STREAK_3_DAYS,
        "target_count": 3,
        "reward_coins": 100,
    },
]


class Command(BaseCommand):
    help = "Создаёт базовый набор квестов для v1forum."

    def handle(self, *args, **options) -> None:
        created_count = 0
        for item in DEFAULT_QUESTS:
            _, created = Quest.objects.get_or_create(
                title=item["title"],
                defaults=item,
            )
            if created:
                created_count += 1
        self.stdout.write(self.style.SUCCESS(f"Квесты синхронизированы. Новых: {created_count}."))
