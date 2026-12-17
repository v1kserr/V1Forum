from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path

from apps.blog.feeds import LatestPostsFeed
from apps.blog.sitemaps import PostSitemap, StaticViewSitemap, TagSitemap
from apps.core.views import robots_txt

sitemaps = {
    "static": StaticViewSitemap,
    "posts": PostSitemap,
    "tags": TagSitemap,
}

urlpatterns = [
    path("admin/", admin.site.urls),
    path("sitemap.xml", sitemap, {"sitemaps": sitemaps}, name="django.contrib.sitemaps.views.sitemap"),
    path("rss/", LatestPostsFeed(), name="rss_feed"),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("", include("apps.core.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("posts/", include("apps.blog.urls")),
    path("chat/", include("apps.chat.urls")),
    path("quests/", include("apps.gamification.urls")),
    path("panel/", include("apps.moderation.urls")),
    path("notifications/", include("apps.notifications.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
