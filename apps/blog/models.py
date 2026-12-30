import html
import re
import secrets

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import slugify

from apps.core.markdown_utils import render_safe_markdown

_CYRILLIC_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}


def to_ascii_slug(value: str, max_length: int = 140) -> str:
    translit = "".join(_CYRILLIC_MAP.get(ch, ch) for ch in value.lower())
    return slugify(translit)[:max_length]


class Tag(models.Model):
    name = models.CharField(max_length=32, unique=True)
    slug = models.SlugField(max_length=40, unique=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            self.slug = to_ascii_slug(self.name, max_length=34) or secrets.token_hex(4)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class Post(models.Model):
    class ArticleType(models.TextChoices):
        DISCUSSION = "discussion", "Обсуждения"
        TUTORIAL = "tutorial", "Обучающие статьи"
        NEWS = "news", "Новости"
        CASE = "case", "Разборы"

    class Status(models.TextChoices):
        PUBLISHED = "published", "Опубликовано"
        DRAFT = "draft", "Черновик"

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="posts",
    )
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PUBLISHED,
        db_index=True,
    )
    article_type = models.CharField(
        max_length=16,
        choices=ArticleType.choices,
        default=ArticleType.DISCUSSION,
        db_index=True,
    )
    series_name = models.CharField(max_length=120, blank=True, default="", db_index=True)
    series_order = models.PositiveSmallIntegerField(default=1)
    is_pinned = models.BooleanField(default=False, db_index=True)
    is_from_creator = models.BooleanField(default=False, db_index=True)
    body_markdown = models.TextField(max_length=30000)
    body_html = models.TextField(editable=False, default="")
    tags = models.ManyToManyField(Tag, blank=True, related_name="posts")
    likes_count = models.PositiveIntegerField(default=0)
    views_count = models.PositiveIntegerField(default=0)
    promoted_until = models.DateTimeField(null=True, blank=True, db_index=True)
    is_hidden = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs) -> None:
        if not self.slug:
            base = to_ascii_slug(self.title, max_length=140) or "post"
            candidate = f"{base}-{secrets.token_hex(3)}"
            while Post.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f"{base}-{secrets.token_hex(3)}"
            self.slug = candidate
        self.body_html = render_safe_markdown(self.body_markdown)
        super().save(*args, **kwargs)

    def get_absolute_url(self) -> str:
        return reverse("blog:detail", kwargs={"slug": self.slug})

    @property
    def is_promoted(self) -> bool:
        return bool(self.promoted_until and self.promoted_until > timezone.now())

    @property
    def seo_description(self) -> str:
        plain = html.unescape(strip_tags(self.body_html or ""))
        plain = re.sub(r"\s+", " ", plain).strip()
        if len(plain) <= 155:
            return plain
        return plain[:152].rstrip() + "..."

    @property
    def reading_time_minutes(self) -> int:
        words = len((self.body_markdown or "").split())
        return max(1, round(words / 180))

    def __str__(self) -> str:
        return self.title


class PostLike(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="post_likes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["post", "user"], name="unique_post_like"),
        ]


class PostBookmark(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="bookmarks")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="post_bookmarks",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["post", "user"], name="unique_post_bookmark"),
        ]


class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    parent = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="replies",
    )
    body_markdown = models.TextField(max_length=3000)
    body_html = models.TextField(editable=False, default="")
    is_solution = models.BooleanField(default=False, db_index=True)
    is_edited = models.BooleanField(default=False)
    is_hidden = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]

    def save(self, *args, **kwargs) -> None:
        self.body_html = render_safe_markdown(self.body_markdown)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"Comment by {self.author} on {self.post_id}"


def build_comment_tree(comments) -> list[dict]:
    """Builds a depth-capped, cycle-safe list of threaded comment nodes."""
    by_parent: dict[int | None, list[Comment]] = {}
    comment_ids = {c.id for c in comments}
    for comment in comments:
        parent_id = comment.parent_id if comment.parent_id in comment_ids else None
        by_parent.setdefault(parent_id, []).append(comment)

    ordered: list[dict] = []
    visited: set[int] = set()

    def walk(parent_id: int | None, depth: int) -> None:
        for node in by_parent.get(parent_id, []):
            if node.id in visited:
                continue
            visited.add(node.id)
            capped = min(depth, 4)
            ordered.append({"comment": node, "depth": capped, "depth_class": f"comment-depth-{capped}"})
            walk(node.id, depth + 1)

    walk(None, 0)
    return ordered


class Poll(models.Model):
    post = models.OneToOneField(Post, on_delete=models.CASCADE, related_name="poll")
    question = models.CharField(max_length=160)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.question


class PollOption(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="options")
    text = models.CharField(max_length=100)
    votes_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.text


class PollVote(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="votes")
    option = models.ForeignKey(PollOption, on_delete=models.CASCADE, related_name="votes")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="poll_votes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["poll", "user"], name="unique_poll_vote"),
        ]
