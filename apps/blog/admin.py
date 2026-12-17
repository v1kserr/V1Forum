from django.contrib import admin

from apps.blog.models import Comment, Poll, PollOption, PollVote, Post, PostLike, Tag


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("title", "author", "likes_count", "views_count", "is_hidden", "created_at")
    list_filter = ("is_hidden", "created_at")
    search_fields = ("title", "author__username")


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("post", "author", "is_hidden", "created_at")
    list_filter = ("is_hidden", "created_at")


admin.site.register(PostLike)
admin.site.register(Poll)
admin.site.register(PollOption)
admin.site.register(PollVote)
