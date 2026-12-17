from datetime import timedelta
import hashlib
import re
from typing import Tuple

from django.core.cache import cache
from django.utils import timezone

from apps.accounts.models import User
from apps.moderation.models import ModerationLog, SpamRule

URL_PATTERN = re.compile(r"https?://\S+", re.IGNORECASE)


def check_content_for_spam(user: User, text: str, context: str = "post") -> Tuple[bool, str]:
    """
    Applies layered anti-spam checks:
    1) Active mute check
    2) Duplicate text flood guard (180s window)
    3) Newcomer external-link restrictions (<24h & 0 published posts)
    4) Active SpamRule stop-words with automatic 15m mute after 3 strikes
    """
    if not user or not user.is_authenticated:
        return False, "Требуется авторизация."

    if user.is_moderator_or_admin:
        return True, ""

    now = timezone.now()
    if user.is_currently_muted:
        until_str = timezone.localtime(user.muted_until).strftime("%d.%m %H:%M")
        return False, f"Вы временно ограничены в отправке сообщений до {until_str}."

    normalized = re.sub(r"\s+", " ", (text or "").strip().lower())
    if not normalized:
        return True, ""

    # 1. Stop-word rules (safe case-insensitive substring check, zero ReDoS)
    active_phrases = list(SpamRule.objects.filter(is_active=True).values_list("phrase", flat=True))
    for phrase in active_phrases:
        clean_phrase = phrase.strip().lower()
        if clean_phrase and clean_phrase in normalized:
            strike_key = f"spam_strike:{user.pk}"
            if cache.add(strike_key, 1, timeout=600):
                strikes = 1
            else:
                try:
                    strikes = cache.incr(strike_key)
                except ValueError:
                    strikes = 1
            if strikes >= 3:
                user.muted_until = now + timedelta(minutes=15)
                user.save(update_fields=["muted_until"])
                ModerationLog.objects.create(
                    moderator=None,
                    action="auto_mute",
                    target_type="user",
                    target_id=user.pk,
                    details=f"{user.username}: 3 spam strikes (rule={clean_phrase[:40]})",
                )
                return False, "Сообщение заблокировано антиспамом. Выдан автоматический мут на 15 минут."
            return False, "Сообщение содержит запрещённую спам-фразу и было отклонено."

    # 2. Duplicate flood check (ignore short single words)
    if len(normalized) >= 12:
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:24]
        dup_key = f"spam_dup:{user.pk}:{context}:{digest}"
        if not cache.add(dup_key, 1, timeout=180):
            return False, "Обнаружена повторная отправка одинакового текста. Подождите немного."

    # 3. Link limits & newcomer guard
    urls = URL_PATTERN.findall(text)
    is_newcomer = (now - user.date_joined) < timedelta(hours=24) and not user.posts.filter(is_hidden=False).exists()
    if is_newcomer:
        if context == "chat" and len(urls) > 0:
            return False, "Новые аккаунты (первые 24ч без статей) не могут отправлять ссылки в общий чат."
        if context in ("post", "comment") and len(urls) > 1:
            return False, "Новые аккаунты могут прикрепить не более 1 ссылки до первой публикации."
    elif context in ("chat", "comment") and len(urls) > 6:
        return False, "Слишком много внешних ссылок в одном сообщении."

    return True, ""
