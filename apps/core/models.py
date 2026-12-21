from django.db import models

from apps.core.markdown_utils import render_safe_markdown

DEFAULT_PAGES = {
    "home": {
        "hero_kicker": "IT COMMUNITY // WINTER CONCRETE",
        "hero_title": "Инженерные заметки, чистый Markdown и живое общение без визуального шума.",
        "hero_subtitle": (
            "Утилитарная платформа для разработчиков и специалистов по безопасности. Пишите статьи с древовидным "
            "обсуждением, обменивайтесь кодом в чате, выполняйте квесты и открывайте зимнюю кастомизацию."
        ),
        "extra_title": "",
        "extra_markdown": "",
        "rules_markdown": "",
    },
    "about": {
        "hero_kicker": "MANIFESTO // WINTER CONCRETE",
        "hero_title": "О платформе v1forum",
        "hero_subtitle": (
            "v1forum — утилитарное IT-сообщество с холодным минималистичным интерфейсом, построенное без лишнего "
            "визуального шума. Только текст, код, структурные блоки и безопасность по умолчанию."
        ),
        "extra_title": "Возможности и стек",
        "extra_markdown": (
            "- Разделённый редактор Markdown с живым серверным предпросмотром и подсветкой синтаксиса.\n"
            "- Древовидные комментарии, отметка решений, опросы и закладки.\n"
            "- Тематические комнаты реалтайм-чата (WebSockets) со вставкой фрагментов кода.\n"
            "- Квесты, монеты, таблица лидеров и строгая защита (Argon2, CSP, nh3, ORM)."
        ),
        "rules_markdown": (
            "1. **Аргументы вместо шума.** Критикуйте код и архитектуру без перехода на личности.\n"
            "2. **Ответственная безопасность.** Запрещены спам, фишинг, доксинг и вредоносное ПО.\n"
            "3. **Культура оформления.** Форматируйте листинги в Markdown или через кнопку «+ Код»."
        ),
    },
}


class SiteBanner(models.Model):
    message = models.CharField(max_length=220)
    url = models.CharField(max_length=200, blank=True, default="")
    is_active = models.BooleanField(default=False, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def save(self, *args, **kwargs) -> None:
        raw = (self.url or "").strip()
        if raw and not (raw.startswith("/") or raw.startswith("https://") or raw.startswith("http://")):
            self.url = ""
        else:
            self.url = raw
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.message[:60]


class SitePage(models.Model):
    slug = models.SlugField(max_length=32, unique=True)
    hero_kicker = models.CharField(max_length=80, default="")
    hero_title = models.CharField(max_length=180, default="")
    hero_subtitle = models.TextField(max_length=1200, default="")
    extra_title = models.CharField(max_length=120, blank=True, default="")
    extra_markdown = models.TextField(max_length=10000, blank=True, default="")
    extra_html = models.TextField(editable=False, default="")
    rules_markdown = models.TextField(max_length=10000, blank=True, default="")
    rules_html = models.TextField(editable=False, default="")
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs) -> None:
        self.extra_html = render_safe_markdown(self.extra_markdown)
        self.rules_html = render_safe_markdown(self.rules_markdown)
        super().save(*args, **kwargs)

    @classmethod
    def get_page(cls, slug: str) -> "SitePage":
        defaults = DEFAULT_PAGES.get(slug, {})
        obj, _ = cls.objects.get_or_create(slug=slug, defaults=defaults)
        return obj

    def __str__(self) -> str:
        return self.slug
