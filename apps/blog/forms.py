import re
import secrets
from typing import List

from django import forms

from apps.blog.models import Comment, Poll, PollOption, Post, Tag, to_ascii_slug

TAG_PATTERN = re.compile(r"^[a-zA-Z0-9а-яА-ЯёЁ_+\-#.]{2,24}$")


class PostForm(forms.ModelForm):
    article_type = forms.ChoiceField(
        required=False,
        choices=Post.ArticleType.choices,
        initial=Post.ArticleType.DISCUSSION,
        label="Тип публикации",
    )
    tags_input = forms.CharField(
        required=False,
        max_length=140,
        label="Теги (через запятую, до 5)",
        widget=forms.TextInput(attrs={"placeholder": "python, django, security"}),
    )
    poll_question = forms.CharField(
        required=False,
        max_length=160,
        label="Вопрос опроса (необязательно)",
        widget=forms.TextInput(attrs={"placeholder": "Например: Какую БД вы используете в проде?"}),
    )
    poll_options = forms.CharField(
        required=False,
        label="Варианты ответа (по 1 на строке, от 2 до 6)",
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "maxlength": 700,
                "placeholder": "PostgreSQL\nSQLite\nMySQL\nДругое",
            }
        ),
    )

    class Meta:
        model = Post
        fields = ("title", "article_type", "body_markdown")
        labels = {
            "title": "Заголовок статьи",
            "article_type": "Тип публикации",
            "body_markdown": "Текст в формате Markdown",
        }
        widgets = {
            "title": forms.TextInput(attrs={"maxlength": 160, "placeholder": "Например: Защита Django 5 от XSS и CSRF"}),
            "body_markdown": forms.Textarea(
                attrs={
                    "rows": 14,
                    "maxlength": 30000,
                    "placeholder": "# Введение\n\nПишите в Markdown. Поддерживаются блоки кода:\n\n```python\nprint('v1forum')\n```",
                }
            ),
        }

    def clean_title(self) -> str:
        title = self.cleaned_data["title"].strip()
        if len(title) < 5:
            raise forms.ValidationError("Заголовок должен содержать минимум 5 символов.")
        return title

    def clean_body_markdown(self) -> str:
        body = self.cleaned_data["body_markdown"].strip()
        if len(body) < 20:
            raise forms.ValidationError("Текст статьи должен содержать минимум 20 символов.")
        return body

    def clean_article_type(self) -> str:
        return self.cleaned_data.get("article_type") or Post.ArticleType.DISCUSSION

    def clean_tags_input(self) -> List[str]:
        raw = self.cleaned_data.get("tags_input", "")
        if not raw.strip():
            return []
        tags = []
        seen = set()
        for part in raw.split(","):
            clean_tag = part.strip().lower()
            if not clean_tag:
                continue
            if not TAG_PATTERN.match(clean_tag):
                raise forms.ValidationError(
                    f"Некорректный тег «{clean_tag}». Используйте 2–24 символа без спецсимволов."
                )
            if clean_tag not in seen:
                seen.add(clean_tag)
                tags.append(clean_tag)
        if len(tags) > 5:
            raise forms.ValidationError("Можно указать не более 5 тегов.")
        return tags

    def clean(self):
        cleaned = super().clean()
        q = (cleaned.get("poll_question") or "").strip()
        raw_opts = (cleaned.get("poll_options") or "").strip()
        opts = [line.strip()[:100] for line in raw_opts.splitlines() if line.strip()]
        if q and len(opts) < 2:
            raise forms.ValidationError("Для опроса нужно минимум 2 варианта ответа (по одному на строке).")
        if opts and not q:
            raise forms.ValidationError("Укажите вопрос для опроса.")
        if len(opts) > 6:
            raise forms.ValidationError("В опросе может быть не более 6 вариантов ответа.")
        cleaned["poll_question"] = q
        cleaned["parsed_poll_options"] = opts
        return cleaned

    def save_tags(self, post: Post) -> None:
        tag_names = self.cleaned_data.get("tags_input", [])
        tag_objs = []
        for name in tag_names:
            slug = to_ascii_slug(name, max_length=34) or f"tag-{secrets.token_hex(3)}"
            tag_obj, _ = Tag.objects.get_or_create(slug=slug, defaults={"name": name})
            tag_objs.append(tag_obj)
        post.tags.set(tag_objs)

    def save_poll(self, post: Post) -> None:
        q = self.cleaned_data.get("poll_question")
        opts = self.cleaned_data.get("parsed_poll_options") or []
        if not q or len(opts) < 2:
            return
        if Poll.objects.filter(post=post).exists():
            return
        poll = Poll.objects.create(post=post, question=q)
        PollOption.objects.bulk_create([PollOption(poll=poll, text=opt) for opt in opts])


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("body_markdown",)
        labels = {"body_markdown": "Комментарий (Markdown)"}
        widgets = {
            "body_markdown": forms.Textarea(
                attrs={
                    "rows": 3,
                    "maxlength": 3000,
                    "placeholder": "Ваш комментарий (поддерживается Markdown и `код`)...",
                }
            )
        }

    def clean_body_markdown(self) -> str:
        body = self.cleaned_data["body_markdown"].strip()
        if len(body) < 2:
            raise forms.ValidationError("Комментарий слишком короткий.")
        return body
