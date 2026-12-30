from django.db.models import Case, Count, IntegerField, Q, QuerySet, Value, When
from django.utils import timezone

from apps.blog.models import Post


def get_recommended_posts(user, base_qs: QuerySet | None = None, limit: int | None = None) -> QuerySet:
    """
    Returns posts ordered according to the user's configured recommendation_mode,
    preferred_tags, and active promotion boost.
    """
    now = timezone.now()
    qs = base_qs if base_qs is not None else Post.objects.filter(is_hidden=False, status=Post.Status.PUBLISHED)
    qs = qs.select_related("author").prefetch_related("tags").annotate(
        comments_total=Count("comments", filter=Q(comments__is_hidden=False), distinct=True),
        is_promo_active=Case(
            When(promoted_until__gt=now, then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        ),
    )

    preferred_ids = []
    mode = "balanced"
    if user and user.is_authenticated:
        preferred_ids = list(user.preferred_tags.values_list("id", flat=True))
        mode = user.recommendation_mode

    if preferred_ids:
        qs = qs.annotate(
            tag_match=Count("tags", filter=Q(tags__in=preferred_ids), distinct=True)
        )
    else:
        qs = qs.annotate(tag_match=Value(0, output_field=IntegerField()))

    if mode == "tags_only" and preferred_ids:
        qs = qs.filter(tags__in=preferred_ids).distinct().order_by("-is_pinned", "-is_promo_active", "-tag_match", "-likes_count", "-created_at")
    elif mode == "popular":
        qs = qs.order_by("-is_pinned", "-is_promo_active", "-likes_count", "-views_count", "-created_at")
    elif mode == "fresh":
        qs = qs.order_by("-is_pinned", "-is_promo_active", "-created_at")
    else:
        qs = qs.order_by("-is_pinned", "-is_promo_active", "-tag_match", "-likes_count", "-views_count", "-created_at")

    if limit is not None:
        return qs[:limit]
    return qs
