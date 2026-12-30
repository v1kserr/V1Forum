from django.contrib.sitemaps import Sitemap
from django.db.models import Count, Q
from django.urls import reverse

from apps.blog.models import Post, Tag


class StaticViewSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        return ["core:home", "blog:list", "core:about", "gamification:quests", "gamification:shop"]

    def location(self, item: str) -> str:
        return reverse(item)


class PostSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.9

    def items(self):
        return Post.objects.filter(is_hidden=False, status=Post.Status.PUBLISHED).order_by("-updated_at")

    def lastmod(self, obj: Post):
        return obj.updated_at


class TagSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.5

    def items(self):
        return (
            Tag.objects.annotate(
                post_cnt=Count("posts", filter=Q(posts__is_hidden=False, posts__status=Post.Status.PUBLISHED))
            )
            .filter(post_cnt__gt=0)
            .order_by("-post_cnt", "name")
        )

    def location(self, obj: Tag) -> str:
        return f"{reverse('blog:list')}?tag={obj.slug}"
