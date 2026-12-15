import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.blog.forms import CommentForm, PostForm
from apps.blog.models import Comment, Post, PostBookmark, PostLike, Tag, build_comment_tree
from apps.blog.recommendations import get_recommended_posts
from apps.core.markdown_utils import ALLOWED_CODE_LANGUAGES
from apps.core.ratelimit import check_rate_limit
from apps.gamification.services import QuestEngine


def post_list_view(request: HttpRequest) -> HttpResponse:
    tag_slug = request.GET.get("tag", "").strip()
    query = request.GET.get("q", "").strip()[:100]
    sort = request.GET.get("sort", "new").strip()
    bookmarked_only = request.GET.get("bookmarked", "") == "1" and request.user.is_authenticated

    posts_qs = (
        Post.objects.filter(is_hidden=False)
        .select_related("author")
        .prefetch_related("tags")
        .annotate(comments_total=Count("comments", filter=Q(comments__is_hidden=False), distinct=True))
    )
    active_tag = None
    if tag_slug:
        active_tag = get_object_or_404(Tag, slug=tag_slug)
        posts_qs = posts_qs.filter(tags=active_tag)
    if bookmarked_only:
        posts_qs = posts_qs.filter(bookmarks__user=request.user)
    if query:
        posts_qs = posts_qs.filter(Q(title__icontains=query) | Q(body_markdown__icontains=query))

    if sort == "recommended":
        posts_qs = get_recommended_posts(request.user, base_qs=posts_qs)
    elif sort == "top":
        posts_qs = posts_qs.order_by("-likes_count", "-created_at")
    else:
        sort = "new"
        posts_qs = posts_qs.order_by("-created_at")

    paginator = Paginator(posts_qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))
    popular_tags = (
        Tag.objects.annotate(post_cnt=Count("posts", filter=Q(posts__is_hidden=False)))
        .filter(post_cnt__gt=0)
        .order_by("-post_cnt", "name")[:15]
    )

    return render(
        request,
        "blog/post_list.html",
        {
            "page_obj": page_obj,
            "popular_tags": popular_tags,
            "active_tag": active_tag,
            "query": query,
            "sort": sort,
            "bookmarked_only": bookmarked_only,
            "noindex": bool(query or bookmarked_only),
        },
    )


def post_detail_view(request: HttpRequest, slug: str) -> HttpResponse:
    post = get_object_or_404(
        Post.objects.select_related("author").prefetch_related("tags"),
        slug=slug,
    )
    if post.is_hidden and not (request.user.is_authenticated and request.user.is_moderator_or_admin):
        raise PermissionDenied("Публикация скрыта модератором.")

    Post.objects.filter(pk=post.pk).update(views_count=F("views_count") + 1)
    post.views_count += 1

    comments = list(
        Comment.objects.filter(post=post, is_hidden=False)
        .select_related("author")
        .order_by("created_at")
    )
    comment_tree = build_comment_tree(comments)
    user_liked = False
    user_bookmarked = False
    if request.user.is_authenticated:
        user_liked = PostLike.objects.filter(post=post, user=request.user).exists()
        user_bookmarked = PostBookmark.objects.filter(post=post, user=request.user).exists()

    post_url = request.build_absolute_uri(post.get_absolute_url())
    json_ld_obj = {
        "@context": "https://schema.org",
        "@type": "DiscussionForumPosting",
        "headline": post.title,
        "description": post.seo_description,
        "url": post_url,
        "datePublished": post.created_at.isoformat(),
        "dateModified": post.updated_at.isoformat(),
        "author": {
            "@type": "Person",
            "name": post.author.display_name or post.author.username,
            "url": request.build_absolute_uri(f"/accounts/u/{post.author.username}/"),
        },
        "interactionStatistic": [
            {
                "@type": "InteractionCounter",
                "interactionType": "https://schema.org/LikeAction",
                "userInteractionCount": post.likes_count,
            },
            {
                "@type": "InteractionCounter",
                "interactionType": "https://schema.org/CommentAction",
                "userInteractionCount": len(comments),
            },
        ],
    }
    json_ld = json.dumps(json_ld_obj, ensure_ascii=False).replace("</", "<\\/")

    return render(
        request,
        "blog/post_detail.html",
        {
            "post": post,
            "comments_count": len(comments),
            "comment_tree": comment_tree,
            "comment_form": CommentForm(),
            "user_liked": user_liked,
            "user_bookmarked": user_bookmarked,
            "json_ld": json_ld,
            "post_canonical_url": post_url,
        },
    )


@login_required
def post_create_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        allowed, _, retry_after = check_rate_limit("create_post", str(request.user.pk), limit=5, window_seconds=600)
        if not allowed:
            messages.error(request, f"Слишком частое создание постов. Подождите {retry_after} сек.")
            return render(request, "blog/post_form.html", {"form": PostForm(request.POST), "is_edit": False}, status=429)

        form = PostForm(request.POST)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.save()
            form.save_tags(post)
            rewarded = QuestEngine.record_event(request.user, "create_post")
            messages.success(request, "Статья опубликована.")
            for q_msg in rewarded:
                messages.success(request, q_msg)
            return redirect("blog:detail", slug=post.slug)
    else:
        form = PostForm()

    return render(
        request,
        "blog/post_form.html",
        {"form": form, "is_edit": False, "code_languages": ALLOWED_CODE_LANGUAGES},
    )


@login_required
def post_edit_view(request: HttpRequest, slug: str) -> HttpResponse:
    post = get_object_or_404(Post, slug=slug)
    if post.author_id != request.user.id and not request.user.is_moderator_or_admin:
        raise PermissionDenied("Нет прав на редактирование этой статьи.")

    if request.method == "POST":
        form = PostForm(request.POST, instance=post)
        if form.is_valid():
            updated_post = form.save()
            form.save_tags(updated_post)
            messages.success(request, "Статья обновлена.")
            return redirect("blog:detail", slug=updated_post.slug)
    else:
        existing_tags = ", ".join(post.tags.values_list("name", flat=True))
        form = PostForm(instance=post, initial={"tags_input": existing_tags})

    return render(
        request,
        "blog/post_form.html",
        {"form": form, "post": post, "is_edit": True, "code_languages": ALLOWED_CODE_LANGUAGES},
    )


@login_required
@require_POST
def post_delete_view(request: HttpRequest, slug: str) -> HttpResponse:
    post = get_object_or_404(Post, slug=slug)
    if post.author_id != request.user.id and not request.user.is_moderator_or_admin:
        raise PermissionDenied("Нет прав на удаление этой статьи.")
    post.delete()
    messages.info(request, "Статья удалена.")
    return redirect("blog:list")


@login_required
@require_POST
def post_like_toggle_api(request: HttpRequest, slug: str) -> JsonResponse:
    allowed, _, retry_after = check_rate_limit("like_post", str(request.user.pk), limit=30, window_seconds=60)
    if not allowed:
        return JsonResponse({"error": f"Слишком много запросов. Подождите {retry_after} сек."}, status=429)

    with transaction.atomic():
        post = get_object_or_404(Post.objects.select_for_update(), slug=slug, is_hidden=False)
        existing = PostLike.objects.filter(post=post, user=request.user).first()
        if existing:
            existing.delete()
            post.likes_count = max(0, post.likes_count - 1)
            liked = False
        else:
            PostLike.objects.create(post=post, user=request.user)
            post.likes_count += 1
            liked = True
        post.save(update_fields=["likes_count"])

    return JsonResponse({"liked": liked, "likes_count": post.likes_count})


@login_required
@require_POST
def post_bookmark_toggle_api(request: HttpRequest, slug: str) -> JsonResponse:
    allowed, _, retry_after = check_rate_limit("bookmark_post", str(request.user.pk), limit=30, window_seconds=60)
    if not allowed:
        return JsonResponse({"error": f"Слишком много запросов. Подождите {retry_after} сек."}, status=429)

    with transaction.atomic():
        post = get_object_or_404(Post, slug=slug, is_hidden=False)
        existing = PostBookmark.objects.filter(post=post, user=request.user).first()
        if existing:
            existing.delete()
            bookmarked = False
        else:
            PostBookmark.objects.create(post=post, user=request.user)
            bookmarked = True

    return JsonResponse({"bookmarked": bookmarked})


@login_required
@require_POST
def comment_create_view(request: HttpRequest, slug: str) -> HttpResponse:
    post = get_object_or_404(Post, slug=slug, is_hidden=False)
    allowed, _, retry_after = check_rate_limit("create_comment", str(request.user.pk), limit=10, window_seconds=120)
    if not allowed:
        messages.error(request, f"Слишком частые комментарии. Подождите {retry_after} сек.")
        return redirect("blog:detail", slug=post.slug)

    form = CommentForm(request.POST)
    if form.is_valid():
        parent_obj = None
        raw_parent_id = request.POST.get("parent_id", "").strip()
        if raw_parent_id:
            try:
                pid = int(raw_parent_id)
                parent_obj = Comment.objects.filter(pk=pid, post=post, is_hidden=False).first()
            except ValueError:
                parent_obj = None
            if parent_obj is None:
                messages.error(request, "Родительский комментарий не найден.")
                return redirect("blog:detail", slug=post.slug)

        comment = form.save(commit=False)
        comment.post = post
        comment.author = request.user
        comment.parent = parent_obj
        comment.save()
        rewarded = QuestEngine.record_event(request.user, "create_comment")
        messages.success(request, "Комментарий добавлен.")
        for q_msg in rewarded:
            messages.success(request, q_msg)
    else:
        for err in form.errors.values():
            messages.error(request, err[0])

    return redirect("blog:detail", slug=post.slug)
