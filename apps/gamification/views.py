from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from django.utils import timezone

from apps.accounts.models import User
from apps.blog.models import Post
from apps.gamification.models import CoinTransaction, Quest, UserQuestProgress
from apps.gamification.services import (
    LEGEND_BADGE_COST,
    ONCE_SENTINEL_DATE,
    PREMIUM_PLANS,
    PROMOTE_POST_COST,
    ShopService,
)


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
    user_posts = []
    transactions = []
    if request.user.is_authenticated:
        user_posts = Post.objects.filter(
            author=request.user, is_hidden=False, status=Post.Status.PUBLISHED
        ).order_by("-created_at")[:20]
        transactions = CoinTransaction.objects.filter(user=request.user)[:20]
    return render(
        request,
        "gamification/shop.html",
        {
            "plans": list(PREMIUM_PLANS.values()),
            "user_posts": user_posts,
            "transactions": transactions,
            "promote_cost": PROMOTE_POST_COST,
            "legend_cost": LEGEND_BADGE_COST,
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


@login_required
@require_POST
def promote_post_view(request: HttpRequest) -> HttpResponse:
    try:
        post_id = int(request.POST.get("post_id", "0"))
    except ValueError:
        post_id = 0
    ok, msg = ShopService.promote_post(request.user, post_id)
    if ok:
        messages.success(request, msg)
    else:
        messages.error(request, msg)
    return redirect("gamification:shop")


@login_required
@require_POST
def buy_legend_badge_view(request: HttpRequest) -> HttpResponse:
    ok, msg = ShopService.buy_legend_badge(request.user)
    if ok:
        messages.success(request, msg)
    else:
        messages.error(request, msg)
    return redirect("gamification:shop")


def leaderboard_view(request: HttpRequest) -> HttpResponse:
    public_users = User.objects.filter(is_banned=False, is_profile_private=False)
    top_coins = public_users.order_by("-coins", "-streak_days")[:15]
    top_streaks = public_users.filter(streak_days__gt=0).order_by("-streak_days", "-coins")[:15]
    top_authors = (
        public_users.annotate(
            posts_cnt=Count("posts", filter=Q(posts__is_hidden=False), distinct=True),
            likes_received=Sum("posts__likes_count", filter=Q(posts__is_hidden=False)),
        )
        .filter(posts_cnt__gt=0)
        .order_by("-likes_received", "-posts_cnt")[:15]
    )
    return render(
        request,
        "gamification/leaderboard.html",
        {
            "top_coins": top_coins,
            "top_streaks": top_streaks,
            "top_authors": top_authors,
        },
    )
