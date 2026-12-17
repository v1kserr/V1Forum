import re
from typing import Iterable, Optional

from apps.accounts.models import User
from apps.notifications.models import Notification

MENTION_PATTERN = re.compile(r"(?<![a-zA-Z0-9_])@([a-zA-Z0-9_]{3,24})")


class NotificationService:
    @staticmethod
    def notify(
        recipient: Optional[User],
        actor: Optional[User],
        notif_type: str,
        title: str,
        url: str = "",
        deduplicate: bool = False,
    ) -> Optional[Notification]:
        if not recipient or recipient.is_banned:
            return None
        if actor and recipient.pk == actor.pk:
            return None
        safe_url = url if (url and url.startswith("/")) else ""
        if deduplicate:
            exists = Notification.objects.filter(
                recipient=recipient,
                actor=actor,
                notif_type=notif_type,
                url=safe_url,
            ).exists()
            if exists:
                return None
        return Notification.objects.create(
            recipient=recipient,
            actor=actor,
            notif_type=notif_type,
            title=title[:160],
            url=safe_url[:255],
        )

    @classmethod
    def notify_mentions(
        cls,
        actor: User,
        text: str,
        url: str,
        context_label: str,
        exclude_ids: Optional[Iterable[int]] = None,
    ) -> int:
        if not text:
            return 0
        raw_names = list(dict.fromkeys(MENTION_PATTERN.findall(text)))[:5]
        if not raw_names:
            return 0
        excluded = set(exclude_ids or [])
        excluded.add(actor.pk)
        targets = User.objects.filter(
            username__in=raw_names,
            is_banned=False,
            allow_mentions=True,
        ).exclude(pk__in=excluded)[:5]
        count = 0
        for target in targets:
            res = cls.notify(
                recipient=target,
                actor=actor,
                notif_type=Notification.NotifType.MENTION,
                title=f"@{actor.username} упомянул вас {context_label}",
                url=url,
            )
            if res is not None:
                count += 1
        return count
