from django.contrib.sitemaps import Sitemap

from apps.blog.models import Post


class PostSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.8

    def items(self):
        return Post.objects.filter(is_hidden=False).order_by("-updated_at")

    def lastmod(self, obj: Post):
        return obj.updated_at
