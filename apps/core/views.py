import json

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from apps.accounts.models import User
from apps.blog.models import Comment, Post, Tag
from apps.blog.recommendations import get_recommended_posts
from apps.chat.models import ChatMessage
from apps.core.markdown_utils import render_safe_markdown
from apps.core.ratelimit import check_rate_limit
from apps.gamification.models import Quest


def home_view(request: HttpRequest) -> HttpResponse:
    latest_posts = (
        Post.objects.filter(is_hidden=False)
        .select_related("author")
        .prefetch_related("tags")
        .annotate(comments_total=Count("comments", filter=Q(comments__is_hidden=False)))
        .order_by("-created_at")[:6]
    )
    top_tags = (
        Tag.objects.annotate(post_cnt=Count("posts", filter=Q(posts__is_hidden=False)))
        .filter(post_cnt__gt=0)
        .order_by("-post_cnt", "name")[:10]
    )
    active_quests = Quest.objects.filter(is_active=True).order_by("quest_type", "id")[:4]
    recent_chat = list(
        ChatMessage.objects.filter(is_deleted=False).select_related("author").order_by("-created_at")[:5]
    )
    recent_chat.reverse()

    recommended_posts = list(get_recommended_posts(request.user, limit=4))
    preferred_tags = []
    if request.user.is_authenticated:
        preferred_tags = list(request.user.preferred_tags.all())

    stats = {
        "users_count": User.objects.filter(is_banned=False).count(),
        "posts_count": Post.objects.filter(is_hidden=False).count(),
        "comments_count": Comment.objects.filter(is_hidden=False).count(),
        "chat_count": ChatMessage.objects.filter(is_deleted=False).count(),
    }
    return render(
        request,
        "core/home.html",
        {
            "latest_posts": latest_posts,
            "recommended_posts": recommended_posts,
            "preferred_tags": preferred_tags,
            "top_tags": top_tags,
            "active_quests": active_quests,
            "recent_chat": recent_chat,
            "stats": stats,
        },
    )


def about_view(request: HttpRequest) -> HttpResponse:
    return render(request, "core/about.html")


@login_required
@require_POST
def markdown_preview_api(request: HttpRequest) -> JsonResponse:
    allowed, _, retry_after = check_rate_limit("md_preview", str(request.user.pk), limit=40, window_seconds=60)
    if not allowed:
        return JsonResponse({"error": f"Rate limit exceeded ({retry_after}s)."}, status=429)

    if len(request.body) > 40000:
        return JsonResponse({"error": "Payload too large."}, status=400)

    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid JSON."}, status=400)

    raw_text = str(data.get("markdown", ""))[:30000]
    safe_html = render_safe_markdown(raw_text)
    return JsonResponse({"html": safe_html})


def robots_txt(request: HttpRequest) -> HttpResponse:
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /panel/",
        "Disallow: /accounts/settings/",
        "Disallow: /accounts/login/",
        "Disallow: /accounts/register/",
        "Disallow: /api/",
        f"Sitemap: {request.build_absolute_uri('/sitemap.xml')}",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")
