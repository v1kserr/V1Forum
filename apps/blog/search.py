from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db import connection
from django.db.models import Q, QuerySet


def filter_posts_by_query(qs: QuerySet, query: str) -> tuple[QuerySet, bool]:
    """
    Uses Russian-language PostgreSQL Full-Text Search (SearchVector + SearchRank)
    when running on PostgreSQL, with parameterized ORM icontains fallback on SQLite.
    Returns (filtered_queryset, is_ranked_by_relevance).
    """
    clean_q = (query or "").strip()[:100]
    if not clean_q:
        return qs, False

    if connection.vendor == "postgresql":
        vector = (
            SearchVector("title", weight="A", config="russian")
            + SearchVector("body_markdown", weight="B", config="russian")
        )
        sq = SearchQuery(clean_q, config="russian", search_type="websearch")
        ranked = (
            qs.annotate(search_rank=SearchRank(vector, sq))
            .filter(Q(search_rank__gte=0.05) | Q(title__icontains=clean_q))
            .order_by("-search_rank", "-created_at")
        )
        return ranked, True

    filtered = qs.filter(Q(title__icontains=clean_q) | Q(body_markdown__icontains=clean_q))
    return filtered, False
