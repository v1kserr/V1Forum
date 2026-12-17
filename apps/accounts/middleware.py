from datetime import timedelta
from typing import Callable

from django.contrib.auth import logout
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.utils import timezone


class BanAndStreakMiddleware:
    """Enforces active/timed bans across HTTP requests and updates daily login streaks."""

    EXEMPT_PATHS = ("/accounts/banned/", "/accounts/logout/", "/static/", "/media/")

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user = getattr(request, "user", None)
        if user and user.is_authenticated:
            # Automatically lift expired timed bans
            if user.is_banned and user.banned_until and user.banned_until <= timezone.now():
                user.is_banned = False
                user.banned_until = None
                user.ban_reason = ""
                user.save(update_fields=["is_banned", "banned_until", "ban_reason"])

            if user.is_currently_banned and not any(request.path.startswith(p) for p in self.EXEMPT_PATHS):
                logout(request)
                if request.path.startswith("/api/") or "application/json" in request.headers.get("Accept", ""):
                    return JsonResponse({"error": "Аккаунт заблокирован."}, status=403)
                return redirect("accounts:banned")

            if not user.is_currently_banned and not request.path.startswith(("/static/", "/media/")):
                today = timezone.localdate()
                if user.last_visit_date != today:
                    self._update_daily_visit(user.pk, today)

        return self.get_response(request)

    @staticmethod
    def _update_daily_visit(user_id: int, today) -> None:
        from apps.accounts.models import User
        from apps.gamification.services import QuestEngine

        with transaction.atomic():
            locked_user = User.objects.select_for_update().get(pk=user_id)
            if locked_user.last_visit_date == today:
                return
            yesterday = today - timedelta(days=1)
            if locked_user.last_visit_date == yesterday:
                locked_user.streak_days += 1
            else:
                locked_user.streak_days = 1
            locked_user.last_visit_date = today
            locked_user.save(update_fields=["streak_days", "last_visit_date"])
            QuestEngine.record_daily_visit(locked_user)
