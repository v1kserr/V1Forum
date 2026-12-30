from dataclasses import dataclass
from datetime import date, timedelta
from typing import Dict, List, Tuple

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.blog.models import Post
from apps.gamification.models import CoinTransaction, Quest, UserQuestProgress

ONCE_SENTINEL_DATE = date(2000, 1, 1)
PROMOTE_POST_COST = 60
LEGEND_BADGE_COST = 250


@dataclass(frozen=True)
class PremiumPlan:
    key: str
    title: str
    days: int
    price_coins: int
    description: str


PREMIUM_PLANS: Dict[str, PremiumPlan] = {
    "week": PremiumPlan(
        key="week",
        title="Premium 7 дней",
        days=7,
        price_coins=100,
        description="Неделя расширенного профиля, бейджей, рамок и выделения в чате.",
    ),
    "month": PremiumPlan(
        key="month",
        title="Premium 30 дней",
        days=30,
        price_coins=350,
        description="Оптимальный тариф на месяц для активных участников сообщества.",
    ),
    "quarter": PremiumPlan(
        key="quarter",
        title="Premium 90 дней",
        days=90,
        price_coins=900,
        description="Максимальная выгода на квартал — полный набор кастомизации.",
    ),
}


class QuestEngine:
    @staticmethod
    def _period_for_quest(quest: Quest) -> date:
        if quest.quest_type == Quest.QuestType.DAILY:
            return timezone.localdate()
        return ONCE_SENTINEL_DATE

    @classmethod
    def record_daily_visit(cls, user: User) -> List[str]:
        rewards: List[str] = []
        rewards.extend(cls.record_event(user, Quest.EventType.DAILY_LOGIN))
        if user.streak_days >= 3:
            rewards.extend(cls.record_event(user, Quest.EventType.STREAK_3_DAYS, set_value=user.streak_days))
        return rewards

    @classmethod
    def record_event(cls, user: User, event_type: str, increment: int = 1, set_value: int | None = None) -> List[str]:
        if not user or not user.is_authenticated or user.is_banned:
            return []

        active_quests = list(Quest.objects.filter(is_active=True, event_type=event_type))
        if not active_quests:
            return []

        notifications: List[str] = []
        with transaction.atomic():
            locked_user = User.objects.select_for_update().get(pk=user.pk)
            for quest in active_quests:
                period = cls._period_for_quest(quest)
                progress_obj, _ = UserQuestProgress.objects.select_for_update().get_or_create(
                    user=locked_user,
                    quest=quest,
                    period_date=period,
                    defaults={"progress": 0, "completed": False},
                )
                if progress_obj.completed:
                    continue

                if set_value is not None:
                    new_progress = min(quest.target_count, max(progress_obj.progress, set_value))
                else:
                    new_progress = min(quest.target_count, progress_obj.progress + increment)

                progress_obj.progress = new_progress
                if new_progress >= quest.target_count:
                    progress_obj.completed = True
                    progress_obj.completed_at = timezone.now()
                    locked_user.coins += quest.reward_coins
                    locked_user.save(update_fields=["coins"])
                    CoinTransaction.objects.create(
                        user=locked_user,
                        amount=quest.reward_coins,
                        reason=f"Квест: {quest.title}",
                    )
                    notifications.append(f"Квест выполнен: «{quest.title}» (+{quest.reward_coins} монет)")
                progress_obj.save(update_fields=["progress", "completed", "completed_at"])

        return notifications


class ShopService:
    @staticmethod
    def purchase_premium(user: User, plan_key: str) -> Tuple[bool, str]:
        plan = PREMIUM_PLANS.get(plan_key)
        if not plan:
            return False, "Выбранный тариф не найден."

        with transaction.atomic():
            locked_user = User.objects.select_for_update().get(pk=user.pk)
            if locked_user.coins < plan.price_coins:
                return False, f"Недостаточно монет. Нужно {plan.price_coins}, доступно {locked_user.coins}."

            now = timezone.now()
            base_dt = locked_user.premium_until if (locked_user.premium_until and locked_user.premium_until > now) else now
            locked_user.coins -= plan.price_coins
            locked_user.premium_until = base_dt + timedelta(days=plan.days)
            locked_user.save(update_fields=["coins", "premium_until"])

            CoinTransaction.objects.create(
                user=locked_user,
                amount=-plan.price_coins,
                reason=f"Покупка {plan.title}",
            )
        return True, f"Подписка «{plan.title}» активирована!"

    @staticmethod
    def promote_post(user: User, post_id: int) -> Tuple[bool, str]:
        with transaction.atomic():
            locked_user = User.objects.select_for_update().get(pk=user.pk)
            if locked_user.coins < PROMOTE_POST_COST:
                return False, f"Недостаточно монет. Нужно {PROMOTE_POST_COST}, доступно {locked_user.coins}."

            post = (
                Post.objects.select_for_update()
                .filter(pk=post_id, author=locked_user, is_hidden=False, status=Post.Status.PUBLISHED)
                .first()
            )
            if not post:
                return False, "Статья не найдена или не принадлежит вам."

            now = timezone.now()
            base_dt = post.promoted_until if (post.promoted_until and post.promoted_until > now) else now
            post.promoted_until = base_dt + timedelta(hours=24)
            post.save(update_fields=["promoted_until"])

            locked_user.coins -= PROMOTE_POST_COST
            locked_user.save(update_fields=["coins"])

            CoinTransaction.objects.create(
                user=locked_user,
                amount=-PROMOTE_POST_COST,
                reason=f"Продвижение статьи на 24ч: {post.title[:50]}",
            )
        return True, f"Статья «{post.title}» поднята в рекомендациях на 24 часа!"

    @staticmethod
    def buy_legend_badge(user: User) -> Tuple[bool, str]:
        with transaction.atomic():
            locked_user = User.objects.select_for_update().get(pk=user.pk)
            if locked_user.has_legend_badge:
                return False, "У вас уже разблокирован эксклюзивный бейдж ❄ LEGEND."
            if locked_user.coins < LEGEND_BADGE_COST:
                return False, f"Недостаточно монет. Нужно {LEGEND_BADGE_COST}, доступно {locked_user.coins}."

            locked_user.coins -= LEGEND_BADGE_COST
            locked_user.has_legend_badge = True
            locked_user.save(update_fields=["coins", "has_legend_badge"])

            CoinTransaction.objects.create(
                user=locked_user,
                amount=-LEGEND_BADGE_COST,
                reason="Покупка бейджа ❄ LEGEND",
            )
        return True, "Эксклюзивный бейдж ❄ LEGEND разблокирован навсегда!"
