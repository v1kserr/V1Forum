from datetime import date, timedelta
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import User, UserFollow
from apps.blog.forms import CommentForm, PostForm
from apps.blog.models import Comment, Poll, PollOption, PollVote, Post, PostBookmark, PostLike, Tag, build_comment_tree
from apps.blog.recommendations import get_recommended_posts
from apps.blog.search import filter_posts_by_query
from apps.core.markdown_utils import ALLOWED_CODE_LANGUAGES
from apps.core.ratelimit import check_rate_limit
from apps.gamification.services import QuestEngine
from apps.moderation.antispam import check_content_for_spam
from apps.notifications.models import Notification
from apps.notifications.services import NotificationService


def post_list_view(request: HttpRequest) -> HttpResponse:
    tab = request.GET.get("tab", "all").strip().lower()
    tag_slug = request.GET.get("tag", "").strip()
    author_filter = request.GET.get("author", "").strip().lstrip("@")[:24]
    period = request.GET.get("period", "").strip().lower()
    date_from_raw = request.GET.get("date_from", "").strip()
    date_to_raw = request.GET.get("date_to", "").strip()
    query = request.GET.get("q", "").strip()[:100]
    sort = request.GET.get("sort", "new").strip().lower()
    bookmarked_only = request.GET.get("bookmarked", "") == "1" and request.user.is_authenticated
    following_only = request.GET.get("following", "") == "1" and request.user.is_authenticated
    drafts_only = request.GET.get("drafts", "") == "1" and request.user.is_authenticated

    base_filter = Q(is_hidden=False, author=request.user, status=Post.Status.DRAFT) if drafts_only else Q(is_hidden=False, status=Post.Status.PUBLISHED)
    posts_qs = (
        Post.objects.filter(base_filter)
        .select_related("author")
        .prefetch_related("tags")
        .annotate(comments_total=Count("comments", filter=Q(comments__is_hidden=False), distinct=True))
    )

    valid_article_types = {c[0] for c in Post.ArticleType.choices}
    if tab == "creator":
        posts_qs = posts_qs.filter(is_from_creator=True)
    elif tab in valid_article_types:
        posts_qs = posts_qs.filter(article_type=tab)
    else:
        tab = "all"

    active_tag = None
    if tag_slug:
        active_tag = get_object_or_404(Tag, slug=tag_slug)
        posts_qs = posts_qs.filter(tags=active_tag)
    if author_filter:
        posts_qs = posts_qs.filter(author__username__iexact=author_filter)

    now = timezone.now()
    if period == "today":
        posts_qs = posts_qs.filter(created_at__date=timezone.localdate())
    elif period == "7d":
        posts_qs = posts_qs.filter(created_at__gte=now - timedelta(days=7))
    elif period == "30d":
        posts_qs = posts_qs.filter(created_at__gte=now - timedelta(days=30))
    else:
        period = ""

    if date_from_raw:
        try:
            d_from = date.fromisoformat(date_from_raw)
            posts_qs = posts_qs.filter(created_at__date__gte=d_from)
        except ValueError:
            date_from_raw = ""
    if date_to_raw:
        try:
            d_to = date.fromisoformat(date_to_raw)
            posts_qs = posts_qs.filter(created_at__date__lte=d_to)
        except ValueError:
            date_to_raw = ""

    if bookmarked_only:
        posts_qs = posts_qs.filter(bookmarks__user=request.user)
    if following_only:
        followed_ids = UserFollow.objects.filter(follower=request.user).values_list("following_id", flat=True)
        posts_qs = posts_qs.filter(author_id__in=followed_ids)

    ranked_by_search = False
    if query:
        posts_qs, ranked_by_search = filter_posts_by_query(posts_qs, query)

    if sort == "recommended":
        posts_qs = get_recommended_posts(request.user, base_qs=posts_qs)
    elif sort in ("top", "popular"):
        sort = "popular"
        posts_qs = posts_qs.order_by("-is_pinned", "-likes_count", "-views_count", "-created_at")
    elif sort == "old":
        posts_qs = posts_qs.order_by("-is_pinned", "created_at")
    elif not ranked_by_search:
        sort = "new"
        posts_qs = posts_qs.order_by("-is_pinned", "-created_at")

    paginator = Paginator(posts_qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))
    popular_tags = (
        Tag.objects.annotate(
            post_cnt=Count("posts", filter=Q(posts__is_hidden=False, posts__status=Post.Status.PUBLISHED))
        )
        .filter(post_cnt__gt=0)
        .order_by("-post_cnt", "name")[:15]
    )
    active_authors = (
        User.objects.filter(
            is_banned=False,
            is_profile_private=False,
            posts__is_hidden=False,
            posts__status=Post.Status.PUBLISHED,
        )
        .distinct()
        .order_by("username")[:30]
    )

    return render(
        request,
        "blog/post_list.html",
        {
            "page_obj": page_obj,
            "popular_tags": popular_tags,
            "active_authors": active_authors,
            "article_tabs": [("all", "Все"), ("creator", "От создателя")] + list(Post.ArticleType.choices),
            "tab": tab,
            "active_tag": active_tag,
            "author_filter": author_filter,
            "period": period,
            "date_from": date_from_raw,
            "date_to": date_to_raw,
            "query": query,
            "sort": sort,
            "bookmarked_only": bookmarked_only,
            "following_only": following_only,
            "drafts_only": drafts_only,
            "noindex": bool(
                query or bookmarked_only or following_only or drafts_only or author_filter or date_from_raw or date_to_raw
            ),
        },
    )


def post_detail_view(request: HttpRequest, slug: str) -> HttpResponse:
    post = get_object_or_404(
        Post.objects.select_related("author").prefetch_related("tags"),
        slug=slug,
    )
    if post.is_hidden and not (request.user.is_authenticated and request.user.is_moderator_or_admin):
        raise PermissionDenied("Публикация скрыта модератором.")
    if post.status == Post.Status.DRAFT and not (
        request.user.is_authenticated and (request.user.pk == post.author_id or request.user.is_moderator_or_admin)
    ):
        raise PermissionDenied("Черновик ещё не опубликован.")

    if post.status == Post.Status.PUBLISHED:
        Post.objects.filter(pk=post.pk).update(views_count=F("views_count") + 1)
        post.views_count += 1

    comments = list(
        Comment.objects.filter(post=post, is_hidden=False)
        .select_related("author")
        .order_by("created_at")
    )
    comment_tree = build_comment_tree(comments)
    solution_comment = next((c for c in comments if c.is_solution), None)
    user_liked = False
    user_bookmarked = False
    if request.user.is_authenticated:
        user_liked = PostLike.objects.filter(post=post, user=request.user).exists()
        user_bookmarked = PostBookmark.objects.filter(post=post, user=request.user).exists()

    poll_data = None
    poll = Poll.objects.filter(post=post).prefetch_related("options").first()
    if poll:
        options = list(poll.options.all())
        total_votes = sum(o.votes_count for o in options)
        user_vote_option_id = None
        if request.user.is_authenticated:
            vote_obj = PollVote.objects.filter(poll=poll, user=request.user).first()
            if vote_obj:
                user_vote_option_id = vote_obj.option_id
        poll_rows = []
        for opt in options:
            pct = round((opt.votes_count / total_votes) * 100) if total_votes > 0 else 0
            poll_rows.append(
                {
                    "option": opt,
                    "percent": pct,
                    "is_user_choice": opt.id == user_vote_option_id,
                }
            )
        poll_data = {
            "poll": poll,
            "rows": poll_rows,
            "total_votes": total_votes,
            "has_voted": user_vote_option_id is not None,
        }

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

    series_posts = []
    prev_in_series = None
    next_in_series = None
    if post.series_name and post.status == Post.Status.PUBLISHED:
        series_posts = list(
            Post.objects.filter(
                author=post.author,
                series_name=post.series_name,
                is_hidden=False,
                status=Post.Status.PUBLISHED,
            ).order_by("series_order", "created_at")
        )
        if len(series_posts) > 1:
            for idx, sp in enumerate(series_posts):
                if sp.pk == post.pk:
                    if idx > 0:
                        prev_in_series = series_posts[idx - 1]
                    if idx + 1 < len(series_posts):
                        next_in_series = series_posts[idx + 1]
                    break
        else:
            series_posts = []

    return render(
        request,
        "blog/post_detail.html",
        {
            "post": post,
            "comments_count": len(comments),
            "comment_tree": comment_tree,
            "solution_comment": solution_comment,
            "comment_form": CommentForm(),
            "user_liked": user_liked,
            "user_bookmarked": user_bookmarked,
            "poll_data": poll_data,
            "series_posts": series_posts,
            "prev_in_series": prev_in_series,
            "next_in_series": next_in_series,
            "json_ld": json_ld,
            "post_canonical_url": post_url,
        },
    )


@login_required
def post_create_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        if request.POST.get("website_hp", "").strip():
            messages.error(request, "Антибот-проверка не пройдена.")
            return render(
                request,
                "blog/post_form.html",
                {"form": PostForm(request.POST, user=request.user), "is_edit": False, "code_languages": ALLOWED_CODE_LANGUAGES},
                status=400,
            )

        allowed, _, retry_after = check_rate_limit("create_post", str(request.user.pk), limit=5, window_seconds=600)
        if not allowed:
            messages.error(request, f"Слишком частое создание постов. Подождите {retry_after} сек.")
            return render(
                request,
                "blog/post_form.html",
                {"form": PostForm(request.POST, user=request.user), "is_edit": False, "code_languages": ALLOWED_CODE_LANGUAGES},
                status=429,
            )

        form = PostForm(request.POST, user=request.user)
        if form.is_valid():
            combined_text = f"{form.cleaned_data['title']} {form.cleaned_data['body_markdown']}"
            spam_ok, spam_err = check_content_for_spam(request.user, combined_text, context="post")
            if not spam_ok:
                messages.error(request, spam_err)
                return render(
                    request,
                    "blog/post_form.html",
                    {"form": form, "is_edit": False, "code_languages": ALLOWED_CODE_LANGUAGES},
                    status=400,
                )

            post = form.save(commit=False)
            post.author = request.user
            post.save()
            form.save_tags(post)
            form.save_poll(post)
            if post.status == Post.Status.PUBLISHED:
                rewarded = QuestEngine.record_event(request.user, "create_post")
                NotificationService.notify_mentions(
                    actor=request.user,
                    text=post.body_markdown,
                    url=post.get_absolute_url(),
                    context_label=f"в статье «{post.title[:50]}»",
                )
                messages.success(request, "Статья опубликована.")
                for q_msg in rewarded:
                    messages.success(request, q_msg)
            else:
                messages.success(request, "Черновик сохранён.")
            return redirect("blog:detail", slug=post.slug)
    else:
        form = PostForm(user=request.user)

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
        was_draft = post.status == Post.Status.DRAFT
        form = PostForm(request.POST, instance=post, user=request.user)
        if form.is_valid():
            combined_text = f"{form.cleaned_data['title']} {form.cleaned_data['body_markdown']}"
            spam_ok, spam_err = check_content_for_spam(request.user, combined_text, context="post")
            if not spam_ok:
                messages.error(request, spam_err)
                return render(
                    request,
                    "blog/post_form.html",
                    {"form": form, "post": post, "is_edit": True, "code_languages": ALLOWED_CODE_LANGUAGES},
                    status=400,
                )
            updated_post = form.save()
            form.save_tags(updated_post)
            if was_draft and updated_post.status == Post.Status.PUBLISHED:
                rewarded = QuestEngine.record_event(request.user, "create_post")
                NotificationService.notify_mentions(
                    actor=request.user,
                    text=updated_post.body_markdown,
                    url=updated_post.get_absolute_url(),
                    context_label=f"в статье «{updated_post.title[:50]}»",
                )
                for q_msg in rewarded:
                    messages.success(request, q_msg)
            messages.success(request, "Статья обновлена.")
            return redirect("blog:detail", slug=updated_post.slug)
    else:
        existing_tags = ", ".join(post.tags.values_list("name", flat=True))
        form = PostForm(instance=post, initial={"tags_input": existing_tags}, user=request.user)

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

    if liked:
        NotificationService.notify(
            recipient=post.author,
            actor=request.user,
            notif_type=Notification.NotifType.LIKE,
            title=f"@{request.user.username} оценил вашу статью «{post.title[:50]}»",
            url=post.get_absolute_url(),
            deduplicate=True,
        )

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
def poll_vote_view(request: HttpRequest, slug: str) -> HttpResponse:
    allowed, _, retry_after = check_rate_limit("poll_vote", str(request.user.pk), limit=20, window_seconds=60)
    if not allowed:
        messages.error(request, f"Слишком частые запросы. Подождите {retry_after} сек.")
        return redirect("blog:detail", slug=slug)

    post = get_object_or_404(Post, slug=slug, is_hidden=False)
    poll = get_object_or_404(Poll, post=post)
    try:
        option_id = int(request.POST.get("option_id", "0"))
    except ValueError:
        option_id = 0

    with transaction.atomic():
        locked_poll = Poll.objects.select_for_update().get(pk=poll.pk)
        if PollVote.objects.filter(poll=locked_poll, user=request.user).exists():
            messages.info(request, "Вы уже проголосовали в этом опросе.")
            return redirect("blog:detail", slug=post.slug)

        option = PollOption.objects.select_for_update().filter(pk=option_id, poll=locked_poll).first()
        if not option:
            messages.error(request, "Вариант ответа не найден.")
            return redirect("blog:detail", slug=post.slug)

        PollVote.objects.create(poll=locked_poll, option=option, user=request.user)
        option.votes_count += 1
        option.save(update_fields=["votes_count"])

    messages.success(request, "Ваш голос учтён.")
    return redirect("blog:detail", slug=post.slug)


@login_required
@require_POST
def comment_create_view(request: HttpRequest, slug: str) -> HttpResponse:
    post = get_object_or_404(Post, slug=slug, is_hidden=False)
    if request.POST.get("website_hp", "").strip():
        messages.error(request, "Антибот-проверка не пройдена.")
        return redirect("blog:detail", slug=post.slug)

    allowed, _, retry_after = check_rate_limit("create_comment", str(request.user.pk), limit=10, window_seconds=120)
    if not allowed:
        messages.error(request, f"Слишком частые комментарии. Подождите {retry_after} сек.")
        return redirect("blog:detail", slug=post.slug)

    form = CommentForm(request.POST)
    if form.is_valid():
        spam_ok, spam_err = check_content_for_spam(request.user, form.cleaned_data["body_markdown"], context="comment")
        if not spam_ok:
            messages.error(request, spam_err)
            return redirect("blog:detail", slug=post.slug)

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

        notified_ids = []
        if parent_obj and parent_obj.author_id != request.user.id:
            NotificationService.notify(
                recipient=parent_obj.author,
                actor=request.user,
                notif_type=Notification.NotifType.REPLY,
                title=f"@{request.user.username} ответил на ваш комментарий в «{post.title[:50]}»",
                url=post.get_absolute_url(),
            )
            notified_ids.append(parent_obj.author_id)

        if post.author_id != request.user.id and post.author_id not in notified_ids:
            NotificationService.notify(
                recipient=post.author,
                actor=request.user,
                notif_type=Notification.NotifType.REPLY,
                title=f"@{request.user.username} прокомментировал статью «{post.title[:50]}»",
                url=post.get_absolute_url(),
            )
            notified_ids.append(post.author_id)

        NotificationService.notify_mentions(
            actor=request.user,
            text=comment.body_markdown,
            url=post.get_absolute_url(),
            context_label=f"в комментарии к «{post.title[:45]}»",
            exclude_ids=notified_ids,
        )

        rewarded = QuestEngine.record_event(request.user, "create_comment")
        messages.success(request, "Комментарий добавлен.")
        for q_msg in rewarded:
            messages.success(request, q_msg)
    else:
        for err in form.errors.values():
            messages.error(request, err[0])

    return redirect("blog:detail", slug=post.slug)


@login_required
def comment_edit_view(request: HttpRequest, comment_id: int) -> HttpResponse:
    comment = get_object_or_404(Comment.objects.select_related("post"), pk=comment_id, is_hidden=False)
    if comment.author_id != request.user.id and not request.user.is_moderator_or_admin:
        raise PermissionDenied("Нет прав на редактирование комментария.")

    if request.method == "POST":
        form = CommentForm(request.POST, instance=comment)
        if form.is_valid():
            spam_ok, spam_err = check_content_for_spam(request.user, form.cleaned_data["body_markdown"], context="comment")
            if not spam_ok:
                messages.error(request, spam_err)
                return render(request, "blog/comment_edit.html", {"form": form, "comment": comment}, status=400)
            edited = form.save(commit=False)
            edited.is_edited = True
            edited.save()
            messages.success(request, "Комментарий обновлён.")
            return redirect("blog:detail", slug=comment.post.slug)
    else:
        form = CommentForm(instance=comment)

    return render(request, "blog/comment_edit.html", {"form": form, "comment": comment})


@login_required
@require_POST
def comment_delete_view(request: HttpRequest, comment_id: int) -> HttpResponse:
    comment = get_object_or_404(Comment.objects.select_related("post"), pk=comment_id, is_hidden=False)
    if comment.author_id != request.user.id and not request.user.is_moderator_or_admin:
        raise PermissionDenied("Нет прав на удаление комментария.")
    comment.is_hidden = True
    comment.is_solution = False
    comment.save(update_fields=["is_hidden", "is_solution"])
    messages.info(request, "Комментарий удалён.")
    return redirect("blog:detail", slug=comment.post.slug)


@login_required
@require_POST
def comment_solution_view(request: HttpRequest, slug: str, comment_id: int) -> HttpResponse:
    post = get_object_or_404(Post, slug=slug, is_hidden=False)
    if post.author_id != request.user.id and not request.user.is_moderator_or_admin:
        raise PermissionDenied("Только автор статьи или модератор может выбрать решение.")

    comment = get_object_or_404(Comment, pk=comment_id, post=post, is_hidden=False)
    with transaction.atomic():
        new_state = not comment.is_solution
        Comment.objects.filter(post=post, is_solution=True).update(is_solution=False)
        comment.is_solution = new_state
        comment.save(update_fields=["is_solution"])

    if new_state:
        NotificationService.notify(
            recipient=comment.author,
            actor=request.user,
            notif_type=Notification.NotifType.SOLUTION,
            title=f"Ваш комментарий отмечен как решение в «{post.title[:50]}»",
            url=post.get_absolute_url(),
        )
        messages.success(request, "Комментарий отмечен как решение.")
    else:
        messages.info(request, "Отметка решения снята.")
    return redirect("blog:detail", slug=post.slug)
