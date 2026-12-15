import sys
from datetime import timedelta

import django
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import User
from apps.accounts.oauth import is_google_oauth_configured
from apps.blog.models import Comment, Post, Tag
from apps.chat.models import ChatMessage
from apps.gamification.models import CoinTransaction, Quest, UserQuestProgress
from apps.moderation.decorators import moderator_required
from apps.moderation.forms import QuestManageForm
from apps.moderation.models import ModerationLog


def _log_action(moderator: User, action: str, target_type: str, target_id: int, details: str) -> None:
    ModerationLog.objects.create(
        moderator=moderator,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details[:255],
    )


def _build_monitoring_context() -> dict:
    now = timezone.now()
    today = timezone.localdate()
    day_ago = now - timedelta(hours=24)
    week_ago = now - timedelta(days=7)

    post_agg = Post.objects.aggregate(
        total=Count("id"),
        visible=Count("id", filter=Q(is_hidden=False)),
        hidden=Count("id", filter=Q(is_hidden=True)),
        last_24h=Count("id", filter=Q(created_at__gte=day_ago)),
        last_7d=Count("id", filter=Q(created_at__gte=week_ago)),
        views_sum=Sum("views_count"),
        likes_sum=Sum("likes_count"),
    )
    comment_agg = Comment.objects.aggregate(
        total=Count("id"),
        visible=Count("id", filter=Q(is_hidden=False)),
        hidden=Count("id", filter=Q(is_hidden=True)),
        last_24h=Count("id", filter=Q(created_at__gte=day_ago)),
    )
    chat_agg = ChatMessage.objects.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(is_deleted=False)),
        deleted=Count("id", filter=Q(is_deleted=True)),
        last_24h=Count("id", filter=Q(created_at__gte=day_ago)),
    )
    user_agg = User.objects.aggregate(
        total=Count("id"),
        active_today=Count("id", filter=Q(last_visit_date=today)),
        banned=Count("id", filter=Q(is_banned=True)),
        oauth_google=Count("id", filter=Q(google_sub__isnull=False)),
        premium_active=Count("id", filter=Q(premium_until__gt=now)),
        coins_circulation=Sum("coins"),
    )
    economy_agg = CoinTransaction.objects.aggregate(
        earned=Sum("amount", filter=Q(amount__gt=0)),
        spent=Sum("amount", filter=Q(amount__lt=0)),
    )
    quests_completed_today = UserQuestProgress.objects.filter(completed=True, period_date=today).count()
    quests_completed_total = UserQuestProgress.objects.filter(completed=True).count()

    # 7-day daily activity breakdown
    daily_activity = []
    max_activity = 1
    raw_days = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        p_cnt = Post.objects.filter(created_at__date=day).count()
        c_cnt = Comment.objects.filter(created_at__date=day).count()
        m_cnt = ChatMessage.objects.filter(created_at__date=day).count()
        u_cnt = User.objects.filter(date_joined__date=day).count()
        total_events = p_cnt + c_cnt + m_cnt
        if total_events > max_activity:
            max_activity = total_events
        raw_days.append(
            {
                "date": day,
                "posts": p_cnt,
                "comments": c_cnt,
                "chat": m_cnt,
                "users": u_cnt,
                "total": total_events,
            }
        )
    for row in raw_days:
        row["max_total"] = max_activity
        daily_activity.append(row)

    # SVG chart geometry (700x210 viewBox)
    chart_w = 700
    pad_l, pad_r, pad_t, pad_b = 36, 18, 18, 28
    plot_w = chart_w - pad_l - pad_r
    plot_h = 210 - pad_t - pad_b
    y_base = pad_t + plot_h
    step_x = plot_w / max(1, len(daily_activity) - 1)

    total_pts = []
    posts_pts = []
    chat_pts = []
    chart_nodes = []
    for idx, row in enumerate(daily_activity):
        cx = round(pad_l + idx * step_x, 1)
        cy_total = round(y_base - (row["total"] / max_activity) * plot_h, 1)
        cy_posts = round(y_base - (row["posts"] / max_activity) * plot_h, 1)
        cy_chat = round(y_base - (row["chat"] / max_activity) * plot_h, 1)
        total_pts.append(f"{cx},{cy_total}")
        posts_pts.append(f"{cx},{cy_posts}")
        chat_pts.append(f"{cx},{cy_chat}")
        chart_nodes.append(
            {
                "x": cx,
                "y_total": cy_total,
                "y_posts": cy_posts,
                "y_chat": cy_chat,
                "bar_x": round(cx - 6, 1),
                "bar_h": round((row["total"] / max_activity) * plot_h, 1),
                "bar_y": cy_total,
                "label": row["date"].strftime("%d.%m"),
                "tooltip": f"{row['date']:%d.%m}: всего {row['total']} (посты {row['posts']}, комм. {row['comments']}, чат {row['chat']})",
                "total": row["total"],
            }
        )

    area_pts = " ".join([f"{pad_l},{y_base}"] + total_pts + [f"{pad_l + plot_w},{y_base}"])
    chart = {
        "max_val": max_activity,
        "mid_val": round(max_activity / 2, 1),
        "y_top": pad_t,
        "y_mid": round(pad_t + plot_h / 2, 1),
        "y_base": y_base,
        "x_start": pad_l,
        "x_end": pad_l + plot_w,
        "total_polyline": " ".join(total_pts),
        "posts_polyline": " ".join(posts_pts),
        "chat_polyline": " ".join(chat_pts),
        "area_polygon": area_pts,
        "nodes": chart_nodes,
    }

    top_posts = (
        Post.objects.filter(is_hidden=False)
        .select_related("author")
        .order_by("-views_count", "-likes_count")[:5]
    )
    top_authors = (
        User.objects.filter(is_banned=False)
        .annotate(
            posts_cnt=Count("posts", filter=Q(posts__is_hidden=False), distinct=True),
            likes_received=Sum("posts__likes_count", filter=Q(posts__is_hidden=False)),
        )
        .filter(posts_cnt__gt=0)
        .order_by("-posts_cnt", "-likes_received")[:5]
    )

    db_engine = settings.DATABASES["default"]["ENGINE"].rsplit(".", 1)[-1]
    channel_backend = settings.CHANNEL_LAYERS["default"]["BACKEND"].rsplit(".", 1)[-1]

    return {
        "metrics": {
            "users": user_agg,
            "posts": {
                "total": post_agg["total"] or 0,
                "visible": post_agg["visible"] or 0,
                "hidden": post_agg["hidden"] or 0,
                "last_24h": post_agg["last_24h"] or 0,
                "last_7d": post_agg["last_7d"] or 0,
                "views_sum": post_agg["views_sum"] or 0,
                "likes_sum": post_agg["likes_sum"] or 0,
                "tags_count": Tag.objects.count(),
            },
            "comments": comment_agg,
            "chat": chat_agg,
            "economy": {
                "coins_circulation": user_agg["coins_circulation"] or 0,
                "earned": economy_agg["earned"] or 0,
                "spent": abs(economy_agg["spent"] or 0),
                "quests_today": quests_completed_today,
                "quests_total": quests_completed_total,
            },
            "system": {
                "python_version": sys.version.split()[0],
                "django_version": django.get_version(),
                "db_engine": db_engine,
                "channel_backend": channel_backend,
                "debug_mode": settings.DEBUG,
                "google_oauth": is_google_oauth_configured(),
                "server_time": timezone.localtime(now),
            },
        },
        "daily_activity": daily_activity,
        "chart": chart,
        "top_posts": top_posts,
        "top_authors": top_authors,
    }


@moderator_required
def panel_dashboard_view(request: HttpRequest) -> HttpResponse:
    user_query = request.GET.get("uq", "").strip()[:40]
    users_qs = User.objects.all().order_by("-date_joined")
    if user_query:
        users_qs = users_qs.filter(Q(username__icontains=user_query) | Q(email__icontains=user_query))

    users = users_qs[:25]
    posts = Post.objects.select_related("author").order_by("-created_at")[:20]
    comments = Comment.objects.select_related("author", "post").order_by("-created_at")[:20]
    chat_messages = ChatMessage.objects.select_related("author").order_by("-created_at")[:25]
    quests = Quest.objects.all().order_by("-is_active", "quest_type", "id")
    logs = ModerationLog.objects.select_related("moderator").order_by("-created_at")[:25]

    context = {
        "users": users,
        "user_query": user_query,
        "posts": posts,
        "comments": comments,
        "chat_messages": chat_messages,
        "quests": quests,
        "quest_form": QuestManageForm(),
        "logs": logs,
        "roles": User.Role.choices,
    }
    context.update(_build_monitoring_context())
    return render(request, "moderation/panel.html", context)


@moderator_required
@require_POST
def toggle_ban_view(request: HttpRequest, user_id: int) -> HttpResponse:
    target = get_object_or_404(User, pk=user_id)
    if target.pk == request.user.pk or target.is_superuser:
        messages.error(request, "Нельзя заблокировать самого себя или суперпользователя.")
        return redirect("moderation:panel")
    if target.role == User.Role.ADMIN and not request.user.is_superuser:
        messages.error(request, "Только суперпользователь может блокировать администраторов.")
        return redirect("moderation:panel")

    reason = request.POST.get("ban_reason", "").strip()[:200]
    target.is_banned = not target.is_banned
    target.ban_reason = reason if target.is_banned else ""
    target.save(update_fields=["is_banned", "ban_reason"])
    action_label = "ban" if target.is_banned else "unban"
    _log_action(request.user, action_label, "user", target.pk, f"{target.username}: {target.ban_reason or 'ok'}")
    messages.success(request, f"Пользователь {target.username} {'заблокирован' if target.is_banned else 'разблокирован'}.")
    return redirect("moderation:panel")


@moderator_required
@require_POST
def change_role_view(request: HttpRequest, user_id: int) -> HttpResponse:
    if not (request.user.is_superuser or request.user.role == User.Role.ADMIN):
        messages.error(request, "Только администратор может менять роли пользователей.")
        return redirect("moderation:panel")

    target = get_object_or_404(User, pk=user_id)
    if target.pk == request.user.pk or target.is_superuser:
        messages.error(request, "Нельзя изменить роль этому аккаунту.")
        return redirect("moderation:panel")

    new_role = request.POST.get("role", "").strip()
    valid_roles = {choice[0] for choice in User.Role.choices}
    if new_role not in valid_roles:
        messages.error(request, "Некорректная роль.")
        return redirect("moderation:panel")

    target.role = new_role
    target.is_staff = new_role == User.Role.ADMIN
    target.save(update_fields=["role", "is_staff"])
    _log_action(request.user, "change_role", "user", target.pk, f"{target.username} -> {new_role}")
    messages.success(request, f"Роль пользователя {target.username} изменена на {new_role}.")
    return redirect("moderation:panel")


@moderator_required
@require_POST
def grant_coins_view(request: HttpRequest, user_id: int) -> HttpResponse:
    try:
        amount = int(request.POST.get("amount", "0"))
    except ValueError:
        messages.error(request, "Введите целое число монет.")
        return redirect("moderation:panel")

    if amount == 0 or abs(amount) > 100000:
        messages.error(request, "Сумма монет должна быть от -100000 до 100000 (и не 0).")
        return redirect("moderation:panel")

    with transaction.atomic():
        target = get_object_or_404(User.objects.select_for_update(), pk=user_id)
        new_balance = max(0, target.coins + amount)
        actual_delta = new_balance - target.coins
        target.coins = new_balance
        target.save(update_fields=["coins"])
        CoinTransaction.objects.create(
            user=target,
            amount=actual_delta,
            reason=f"Корректировка модератором ({request.user.username})",
        )

    _log_action(request.user, "grant_coins", "user", target.pk, f"{target.username}: {actual_delta:+d} coins")
    messages.success(request, f"Баланс {target.username} обновлён ({actual_delta:+d} монет).")
    return redirect("moderation:panel")


@moderator_required
@require_POST
def grant_premium_view(request: HttpRequest, user_id: int) -> HttpResponse:
    try:
        days = int(request.POST.get("days", "0"))
    except ValueError:
        messages.error(request, "Некорректное количество дней.")
        return redirect("moderation:panel")

    if days < 1 or days > 365:
        messages.error(request, "Укажите от 1 до 365 дней.")
        return redirect("moderation:panel")

    with transaction.atomic():
        target = get_object_or_404(User.objects.select_for_update(), pk=user_id)
        now = timezone.now()
        base = target.premium_until if (target.premium_until and target.premium_until > now) else now
        target.premium_until = base + timedelta(days=days)
        target.save(update_fields=["premium_until"])

    _log_action(request.user, "grant_premium", "user", target.pk, f"{target.username}: +{days}d premium")
    messages.success(request, f"Пользователю {target.username} выдано +{days} дн. Premium.")
    return redirect("moderation:panel")


@moderator_required
@require_POST
def toggle_post_hidden_view(request: HttpRequest, post_id: int) -> HttpResponse:
    post = get_object_or_404(Post, pk=post_id)
    post.is_hidden = not post.is_hidden
    post.save(update_fields=["is_hidden"])
    _log_action(request.user, "toggle_post", "post", post.pk, f"{post.title[:60]} hidden={post.is_hidden}")
    messages.success(request, f"Статья «{post.title}» {'скрыта' if post.is_hidden else 'восстановлена'}.")
    return redirect("moderation:panel")


@moderator_required
@require_POST
def toggle_comment_hidden_view(request: HttpRequest, comment_id: int) -> HttpResponse:
    comment = get_object_or_404(Comment, pk=comment_id)
    comment.is_hidden = not comment.is_hidden
    comment.save(update_fields=["is_hidden"])
    _log_action(request.user, "toggle_comment", "comment", comment.pk, f"hidden={comment.is_hidden}")
    messages.success(request, "Статус комментария обновлён.")
    return redirect("moderation:panel")


@moderator_required
@require_POST
def delete_chat_message_view(request: HttpRequest, msg_id: int) -> HttpResponse:
    msg = get_object_or_404(ChatMessage, pk=msg_id)
    if not msg.is_deleted:
        msg.is_deleted = True
        msg.save(update_fields=["is_deleted"])
        channel_layer = get_channel_layer()
        if channel_layer:
            async_to_sync(channel_layer.group_send)(
                "global_chat",
                {"type": "chat.delete", "message_id": msg.pk},
            )
        _log_action(request.user, "delete_chat_msg", "chat_message", msg.pk, f"author={msg.author.username}")
    messages.success(request, "Сообщение из чата удалено.")
    return redirect("moderation:panel")


@moderator_required
@require_POST
def create_quest_view(request: HttpRequest) -> HttpResponse:
    form = QuestManageForm(request.POST)
    if form.is_valid():
        quest = form.save()
        _log_action(request.user, "create_quest", "quest", quest.pk, quest.title)
        messages.success(request, f"Квест «{quest.title}» создан.")
    else:
        for err in form.errors.values():
            messages.error(request, err[0])
    return redirect("moderation:panel")


@moderator_required
@require_POST
def toggle_quest_view(request: HttpRequest, quest_id: int) -> HttpResponse:
    quest = get_object_or_404(Quest, pk=quest_id)
    quest.is_active = not quest.is_active
    quest.save(update_fields=["is_active"])
    _log_action(request.user, "toggle_quest", "quest", quest.pk, f"{quest.title} active={quest.is_active}")
    messages.success(request, f"Квест «{quest.title}» {'активирован' if quest.is_active else 'приостановлен'}.")
    return redirect("moderation:panel")
