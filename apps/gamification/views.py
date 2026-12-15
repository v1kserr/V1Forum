from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.gamification.models import CoinTransaction, Quest, UserQuestProgress
from apps.gamification.services import ONCE_SENTINEL_DATE, PREMIUM_PLANS, ShopService


def quests_view(request: HttpRequest) -> HttpResponse:
    quests = list(Quest.objects.filter(is_active=True).order_by("quest_type", "id"))
    progress_map = {}
    if request.user.is_authenticated:
        today = timezone.localdate()
        user_progress = UserQuestProgress.objects.filter(
            user=request.user,
            quest__in=quests,
            period_date__in=[today, ONCE_SENTINEL_DATE],
        )
        for p in user_progress:
            expected_period = today if p.quest.quest_type == Quest.QuestType.DAILY else ONCE_SENTINEL_DATE
            if p.period_date == expected_period:
                progress_map[p.quest_id] = p

    quest_rows = []
    for q in quests:
        prog = progress_map.get(q.id)
        current = prog.progress if prog else 0
        pct = min(100, int((current / max(1, q.target_count)) * 100))
        quest_rows.append(
            {
                "quest": q,
                "current": current,
                "completed": bool(prog and prog.completed),
                "percent": pct,
            }
        )

    transactions = []
    if request.user.is_authenticated:
        transactions = CoinTransaction.objects.filter(user=request.user)[:12]

    return render(
        request,
        "gamification/quests.html",
        {
            "quest_rows": quest_rows,
            "transactions": transactions,
        },
    )


def shop_view(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "gamification/shop.html",
        {
            "plans": list(PREMIUM_PLANS.values()),
        },
    )


@login_required
@require_POST
def buy_premium_view(request: HttpRequest) -> HttpResponse:
    plan_key = request.POST.get("plan_key", "").strip()
    ok, msg = ShopService.purchase_premium(request.user, plan_key)
    if ok:
        messages.success(request, msg)
    else:
        messages.error(request, msg)
    return redirect("gamification:shop")
