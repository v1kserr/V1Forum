from django.contrib.syndication.views import Feed

from apps.blog.models import Post


class LatestPostsFeed(Feed):
    title = "v1forum — Новые IT-статьи"
    link = "/posts/"
    description = "Свежие технические публикации и инженерные заметки сообщества v1forum."

    def items(self):
        return (
            Post.objects.filter(is_hidden=False, status=Post.Status.PUBLISHED)
            .select_related("author")
            .order_by("-created_at")[:25]
        )

    def item_title(self, item: Post) -> str:
        return item.title

    def item_description(self, item: Post) -> str:
        return item.seo_description

    def item_author_name(self, item: Post) -> str:
        return item.author.display_name or item.author.username

    def item_pubdate(self, item: Post):
        return item.created_at
