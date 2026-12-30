import os
import shutil
import sys
from datetime import timedelta
from pathlib import Path

import django
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.models import LoginAuditLog, User
from apps.accounts.oauth import is_google_oauth_configured
from apps.blog.models import Comment, Post, Tag
from apps.chat.models import ChatMessage
from apps.core.models import SiteBanner, SitePage
from apps.core.ratelimit import check_rate_limit
from apps.gamification.models import CoinTransaction, Quest, UserQuestProgress
from apps.moderation.decorators import moderator_required
from apps.moderation.forms import QuestManageForm, SitePageForm, SpamRuleForm
from apps.moderation.models import ModerationLog, Report, SpamRule
from apps.notifications.models import Notification
from apps.notifications.services import NotificationService


def _log_action(moderator: User, action: str, target_type: str, target_id: int, details: str) -> None:
    ModerationLog.objects.create(
        moderator=moderator,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details[:255],
    )


def _collect_server_resources() -> dict:
    base_dir = Path(settings.BASE_DIR)
    disk = shutil.disk_usage(base_dir)
    disk_total_gb = round(disk.total / (1024 ** 3), 1)
    disk_used_gb = round(disk.used / (1024 ** 3), 1)
    disk_free_gb = round(disk.free / (1024 ** 3), 1)
    disk_pct = round((disk.used / max(1, disk.total)) * 100, 1)

    ram_total_mb = 0
    ram_used_mb = 0
    ram_pct = 0.0
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        values = {}
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                parts = v.strip().split()
                if parts and parts[0].isdigit():
                    values[k] = int(parts[0])
        if "MemTotal" in values:
            total_kb = values["MemTotal"]
            avail_kb = values.get("MemAvailable", values.get("MemFree", 0))
            used_kb = max(0, total_kb - avail_kb)
            ram_total_mb = round(total_kb / 1024)
            ram_used_mb = round(used_kb / 1024)
            ram_pct = round((used_kb / max(1, total_kb)) * 100, 1)

    try:
        load_1, load_5, load_15 = os.getloadavg()
        load_str = f"{load_1:.2f} / {load_5:.2f} / {load_15:.2f}"
    except OSError:
        load_str = "n/a"

    db_path = Path(str(settings.DATABASES["default"].get("NAME", "")))
    db_size_mb = round(db_path.stat().st_size / (1024 ** 2), 2) if db_path.is_file() else 0.0

    media_dir = Path(settings.MEDIA_ROOT)
    media_bytes = 0
    if media_dir.is_dir():
        for f in media_dir.rglob("*"):
            if f.is_file():
                media_bytes += f.stat().st_size
    media_size_mb = round(media_bytes / (1024 ** 2), 2)

    return {
        "disk_total_gb": disk_total_gb,
        "disk_used_gb": disk_used_gb,
        "disk_free_gb": disk_free_gb,
        "disk_percent": disk_pct,
        "ram_total_mb": ram_total_mb,
        "ram_used_mb": ram_used_mb,
        "ram_percent": ram_pct,
        "load_avg": load_str,
        "db_size_mb": db_size_mb,
        "media_size_mb": media_size_mb,
    }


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
        muted=Count("id", filter=Q(muted_until__gt=now)),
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
                "redis_configured": bool(settings.REDIS_URL),
                "server_time": timezone.localtime(now),
            },
            "resources": _collect_server_resources(),
        },
        "daily_activity": daily_activity,
        "chart": chart,
        "top_posts": top_posts,
        "top_authors": top_authors,
    }


@moderator_required
def panel_dashboard_view(request: HttpRequest) -> HttpResponse:
    user_query = request.GET.get("uq", "").strip()[:40]
    audit_status = request.GET.get("audit_status", "").strip()
    users_qs = User.objects.all().order_by("-date_joined")
    if user_query:
        users_qs = users_qs.filter(Q(username__icontains=user_query) | Q(email__icontains=user_query))

    users = users_qs[:25]
    posts = Post.objects.select_related("author").order_by("-is_pinned", "-created_at")[:25]
    comments = Comment.objects.select_related("author", "post").order_by("-created_at")[:20]
    chat_messages = ChatMessage.objects.select_related("author").order_by("-created_at")[:25]
    quests = Quest.objects.all().order_by("-is_active", "quest_type", "id")
    open_reports = Report.objects.filter(status=Report.Status.OPEN).select_related("reporter").order_by("-created_at")[:30]
    spam_rules = SpamRule.objects.all().order_by("-is_active", "phrase")
    active_banner = SiteBanner.objects.filter(is_active=True).order_by("-updated_at").first()
    logs = ModerationLog.objects.select_related("moderator").order_by("-created_at")[:25]

    audits_qs = LoginAuditLog.objects.select_related("user").order_by("-created_at")
    if audit_status in {c[0] for c in LoginAuditLog.Status.choices}:
        audits_qs = audits_qs.filter(status=audit_status)
    login_audits = audits_qs[:35]

    home_page = SitePage.get_page("home")
    about_page = SitePage.get_page("about")

    context = {
        "users": users,
        "user_query": user_query,
        "audit_status": audit_status,
        "audit_statuses": LoginAuditLog.Status.choices,
        "login_audits": login_audits,
        "posts": posts,
        "comments": comments,
        "chat_messages": chat_messages,
        "quests": quests,
        "quest_form": QuestManageForm(),
        "spam_form": SpamRuleForm(),
        "home_page_form": SitePageForm(instance=home_page, prefix="home"),
        "about_page_form": SitePageForm(instance=about_page, prefix="about"),
        "open_reports": open_reports,
        "spam_rules": spam_rules,
        "active_banner": active_banner,
        "logs": logs,
        "roles": User.Role.choices,
    }
    context.update(_build_monitoring_context())
    return render(request, "moderation/panel.html", context)


@login_required
@require_POST
def submit_report_view(request: HttpRequest) -> HttpResponse:
    allowed, _, retry_after = check_rate_limit("report", str(request.user.pk), limit=10, window_seconds=600)
    is_json = "application/json" in request.headers.get("Accept", "")
    if not allowed:
        msg = f"Слишком много жалоб. Подождите {retry_after} сек."
        if is_json:
            return JsonResponse({"error": msg}, status=429)
        messages.error(request, msg)
        return redirect("core:home")

    target_type = request.POST.get("target_type", "").strip()
    reason = request.POST.get("reason", Report.Reason.SPAM).strip()
    details = request.POST.get("details", "").strip()[:240]
    next_url = request.POST.get("next", "").strip()

    try:
        target_id = int(request.POST.get("target_id", "0"))
    except ValueError:
        target_id = 0

    valid_types = {c[0] for c in Report.TargetType.choices}
    valid_reasons = {c[0] for c in Report.Reason.choices}
    if target_type not in valid_types or target_id <= 0 or reason not in valid_reasons:
        if is_json:
            return JsonResponse({"error": "Некорректные данные жалобы."}, status=400)
        messages.error(request, "Некорректные данные жалобы.")
        return redirect("core:home")

    exists_map = {
        Report.TargetType.POST: Post.objects.filter(pk=target_id, is_hidden=False).exists(),
        Report.TargetType.COMMENT: Comment.objects.filter(pk=target_id, is_hidden=False).exists(),
        Report.TargetType.CHAT: ChatMessage.objects.filter(pk=target_id, is_deleted=False).exists(),
    }
    if not exists_map.get(target_type):
        if is_json:
            return JsonResponse({"error": "Объект жалобы не найден."}, status=404)
        messages.error(request, "Объект жалобы не найден.")
        return redirect("core:home")

    try:
        Report.objects.create(
            reporter=request.user,
            target_type=target_type,
            target_id=target_id,
            reason=reason,
            details=details,
        )
        msg = "Жалоба отправлена администратору."
    except IntegrityError:
        msg = "Ваша жалоба на этот материал уже находится на рассмотрении."

    if is_json:
        return JsonResponse({"ok": True, "message": msg})
    messages.info(request, msg)
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(next_url)
    return redirect("core:home")


@moderator_required
@require_POST
def resolve_report_view(request: HttpRequest, report_id: int) -> HttpResponse:
    report = get_object_or_404(Report, pk=report_id)
    decision = request.POST.get("decision", "dismiss").strip()

    if report.status != Report.Status.OPEN:
        return redirect("moderation:panel")

    if decision == "hide":
        if report.target_type == Report.TargetType.POST:
            Post.objects.filter(pk=report.target_id).update(is_hidden=True)
        elif report.target_type == Report.TargetType.COMMENT:
            Comment.objects.filter(pk=report.target_id).update(is_hidden=True)
        elif report.target_type == Report.TargetType.CHAT:
            msg_obj = ChatMessage.objects.filter(pk=report.target_id, is_deleted=False).first()
            if msg_obj:
                msg_obj.is_deleted = True
                msg_obj.save(update_fields=["is_deleted"])
                channel_layer = get_channel_layer()
                if channel_layer:
                    async_to_sync(channel_layer.group_send)(
                        f"chat_{msg_obj.room}",
                        {"type": "chat.delete", "message_id": report.target_id},
                    )
        report.status = Report.Status.RESOLVED
        NotificationService.notify(
            recipient=report.reporter,
            actor=request.user,
            notif_type=Notification.NotifType.MOD,
            title="Ваша жалоба рассмотрена: контент скрыт модерацией.",
            url="/",
        )
    else:
        report.status = Report.Status.DISMISSED

    report.resolved_by = request.user
    report.resolved_at = timezone.now()
    report.save(update_fields=["status", "resolved_by", "resolved_at"])
    _log_action(request.user, f"report_{report.status}", report.target_type, report.target_id, f"report#{report.pk}")
    messages.success(request, f"Жалоба #{report.pk} обработана ({report.get_status_display()}).")
    return redirect("moderation:panel")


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
    duration = request.POST.get("duration", "forever").strip()

    if target.is_currently_banned:
        target.is_banned = False
        target.banned_until = None
        target.ban_reason = ""
        action_label = "unban"
        details = f"{target.username}: unbanned"
    else:
        duration_map = {
            "1h": timedelta(hours=1),
            "24h": timedelta(hours=24),
            "7d": timedelta(days=7),
            "forever": None,
        }
        delta = duration_map.get(duration, None)
        target.is_banned = True
        target.banned_until = (timezone.now() + delta) if delta else None
        target.ban_reason = reason or "Нарушение правил сообщества."
        action_label = "ban"
        details = f"{target.username} ({duration}): {target.ban_reason}"

    target.save(update_fields=["is_banned", "banned_until", "ban_reason"])
    _log_action(request.user, action_label, "user", target.pk, details)
    messages.success(request, f"Пользователь {target.username} {'заблокирован' if target.is_banned else 'разблокирован'}.")
    return redirect("moderation:panel")


@moderator_required
@require_POST
def mute_user_view(request: HttpRequest, user_id: int) -> HttpResponse:
    target = get_object_or_404(User, pk=user_id)
    if target.pk == request.user.pk or target.is_superuser:
        messages.error(request, "Нельзя выдать мут этому аккаунту.")
        return redirect("moderation:panel")

    duration = request.POST.get("mute_duration", "15m").strip()
    if duration == "unmute":
        target.muted_until = None
        msg = f"Мут с @{target.username} снят."
        details = f"{target.username}: unmuted"
    else:
        mute_map = {
            "15m": timedelta(minutes=15),
            "1h": timedelta(hours=1),
            "24h": timedelta(hours=24),
            "7d": timedelta(days=7),
        }
        delta = mute_map.get(duration, timedelta(minutes=15))
        target.muted_until = timezone.now() + delta
        msg = f"Пользователю @{target.username} выдан мут ({duration})."
        details = f"{target.username}: muted {duration}"
        NotificationService.notify(
            recipient=target,
            actor=request.user,
            notif_type=Notification.NotifType.MOD,
            title=f"Вам выдан временный мут на {duration}.",
            url="/",
        )

    target.save(update_fields=["muted_until"])
    _log_action(request.user, "mute_user", "user", target.pk, details)
    messages.success(request, msg)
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
                f"chat_{msg.room}",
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


@moderator_required
@require_POST
def create_spam_rule_view(request: HttpRequest) -> HttpResponse:
    form = SpamRuleForm(request.POST)
    if form.is_valid():
        rule = form.save()
        _log_action(request.user, "create_spam_rule", "spam_rule", rule.pk, rule.phrase)
        messages.success(request, f"Стоп-фраза «{rule.phrase}» добавлена.")
    else:
        for err in form.errors.values():
            messages.error(request, err[0])
    return redirect("moderation:panel")


@moderator_required
@require_POST
def toggle_spam_rule_view(request: HttpRequest, rule_id: int) -> HttpResponse:
    rule = get_object_or_404(SpamRule, pk=rule_id)
    rule.is_active = not rule.is_active
    rule.save(update_fields=["is_active"])
    _log_action(request.user, "toggle_spam_rule", "spam_rule", rule.pk, f"{rule.phrase} active={rule.is_active}")
    messages.success(request, f"Правило «{rule.phrase}» {'включено' if rule.is_active else 'отключено'}.")
    return redirect("moderation:panel")


@moderator_required
@require_POST
def manage_banner_view(request: HttpRequest) -> HttpResponse:
    banner_action = request.POST.get("banner_action", "save").strip()
    if banner_action == "disable":
        SiteBanner.objects.filter(is_active=True).update(is_active=False)
        _log_action(request.user, "disable_banner", "banner", 0, "disabled")
        messages.info(request, "Системное объявление скрыто.")
        return redirect("moderation:panel")

    message = request.POST.get("message", "").strip()[:220]
    url = request.POST.get("url", "").strip()[:200]
    if not message:
        messages.error(request, "Введите текст объявления.")
        return redirect("moderation:panel")

    SiteBanner.objects.filter(is_active=True).update(is_active=False)
    banner = SiteBanner.objects.create(message=message, url=url, is_active=True)
    _log_action(request.user, "enable_banner", "banner", banner.pk, message[:80])
    messages.success(request, "Системное объявление опубликовано.")
    return redirect("moderation:panel")


def _safe_panel_next(request: HttpRequest) -> str:
    next_url = request.POST.get("next", "").strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return next_url
    return "moderation:panel"


@moderator_required
@require_POST
def toggle_post_pinned_view(request: HttpRequest, post_id: int) -> HttpResponse:
    post = get_object_or_404(Post, pk=post_id)
    post.is_pinned = not post.is_pinned
    post.save(update_fields=["is_pinned"])
    _log_action(request.user, "pin_post", "post", post.pk, f"{post.title[:60]} pinned={post.is_pinned}")
    messages.success(request, f"Статья «{post.title}» {'закреплена вверху списка' if post.is_pinned else 'откреплена'}.")
    target = _safe_panel_next(request)
    return redirect(target)


@moderator_required
@require_POST
def toggle_post_creator_view(request: HttpRequest, post_id: int) -> HttpResponse:
    post = get_object_or_404(Post, pk=post_id)
    post.is_from_creator = not post.is_from_creator
    post.save(update_fields=["is_from_creator"])
    _log_action(request.user, "creator_mark", "post", post.pk, f"{post.title[:60]} creator={post.is_from_creator}")
    messages.success(request, f"Метка «От создателя» {'добавлена' if post.is_from_creator else 'снята'}.")
    target = _safe_panel_next(request)
    return redirect(target)


@moderator_required
@require_POST
def edit_site_page_view(request: HttpRequest, slug: str) -> HttpResponse:
    if slug not in ("home", "about"):
        messages.error(request, "Неизвестная страница.")
        return redirect("moderation:panel")

    page = SitePage.get_page(slug)
    form = SitePageForm(request.POST, instance=page, prefix=slug)
    if form.is_valid():
        form.save()
        _log_action(request.user, "edit_page", "site_page", page.pk, f"slug={slug}")
        messages.success(request, f"Содержимое страницы «{slug}» обновлено.")
    else:
        for err in form.errors.values():
            messages.error(request, err[0])
    return redirect("moderation:panel")
