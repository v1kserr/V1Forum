from urllib.parse import urlparse

from django import forms
from django.contrib.auth.forms import UserCreationForm

from apps.accounts.image_utils import process_avatar_upload
from apps.accounts.models import User
from apps.blog.models import Post, Tag


class RegisterForm(UserCreationForm):
    email = forms.EmailField(
        required=True,
        label="Email",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@domain.dev"}),
    )

    class Meta:
        model = User
        fields = ("username", "email")
        labels = {
            "username": "Имя пользователя (@username)",
        }
        widgets = {
            "username": forms.TextInput(attrs={"autocomplete": "username", "placeholder": "dev_user"}),
        }

    def clean_username(self) -> str:
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Это имя пользователя уже занято.")
        return username

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Пользователь с таким email уже зарегистрирован.")
        return email


class LoginForm(forms.Form):
    username = forms.CharField(
        max_length=24,
        label="Логин",
        widget=forms.TextInput(attrs={"autocomplete": "username", "placeholder": "username"}),
    )
    password = forms.CharField(
        label="Пароль",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "placeholder": "••••••••••"}),
    )


def _validate_http_url(url: str, allowed_host: str | None = None) -> str:
    url = url.strip()
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise forms.ValidationError("Укажите корректную ссылку, начинающуюся с https:// или http://.")
    if allowed_host and parsed.netloc.lower() not in (allowed_host, f"www.{allowed_host}"):
        raise forms.ValidationError(f"Ссылка должна вести на домен {allowed_host}.")
    return url


class ProfileSettingsForm(forms.ModelForm):
    avatar_upload = forms.FileField(
        required=False,
        label="Загрузить новый аватар (PNG, JPEG, WebP до 2 МБ)",
        widget=forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}),
    )
    clear_avatar = forms.BooleanField(
        required=False,
        label="Удалить текущий аватар",
    )

    class Meta:
        model = User
        fields = (
            "username",
            "display_name",
            "email",
            "location",
            "bio",
            "github_url",
            "website_url",
        )
        labels = {
            "username": "Юзернейм (@username)",
            "display_name": "Отображаемое имя",
            "email": "Email",
            "location": "Город / Локация",
            "bio": "О себе (до 280 символов)",
            "github_url": "Профиль GitHub",
            "website_url": "Личный сайт / Блог",
        }
        widgets = {
            "username": forms.TextInput(attrs={"maxlength": 24, "placeholder": "dev_user"}),
            "display_name": forms.TextInput(attrs={"maxlength": 50, "placeholder": "Алексей Соколов"}),
            "email": forms.EmailInput(attrs={"placeholder": "you@domain.dev"}),
            "location": forms.TextInput(attrs={"maxlength": 60, "placeholder": "Москва / UTC+3"}),
            "bio": forms.Textarea(attrs={"rows": 3, "maxlength": 280, "placeholder": "Stack, интересы, опыт..."}),
            "github_url": forms.TextInput(attrs={"placeholder": "https://github.com/username"}),
            "website_url": forms.TextInput(attrs={"placeholder": "https://your-site.dev"}),
        }

    def clean_username(self) -> str:
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Этот юзернейм уже занят другим пользователем.")
        return username

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Этот email уже используется другим аккаунтом.")
        return email

    def clean_display_name(self) -> str:
        return self.cleaned_data.get("display_name", "").strip()

    def clean_location(self) -> str:
        return self.cleaned_data.get("location", "").strip()

    def clean_bio(self) -> str:
        return self.cleaned_data.get("bio", "").strip()

    def clean_github_url(self) -> str:
        return _validate_http_url(self.cleaned_data.get("github_url", ""), allowed_host="github.com")

    def clean_website_url(self) -> str:
        return _validate_http_url(self.cleaned_data.get("website_url", ""))

    def clean_avatar_upload(self):
        file_obj = self.cleaned_data.get("avatar_upload")
        if not file_obj:
            return None
        return process_avatar_upload(file_obj)


class PremiumCustomizationForm(forms.ModelForm):
    class Meta:
        model = User
        fields = (
            "premium_badge",
            "premium_frame",
            "custom_status",
            "status_color",
            "highlight_style",
            "pinned_post",
        )
        labels = {
            "premium_badge": "Зимний / индустриальный бейдж",
            "premium_frame": "Рамка профиля",
            "custom_status": "Кастомный статус (до 60 символов)",
            "status_color": "Цвет статуса",
            "highlight_style": "Выделение в чате и комментариях",
            "pinned_post": "Закреплённая статья в профиле",
        }
        widgets = {
            "custom_status": forms.TextInput(attrs={"maxlength": 60, "placeholder": "Например: Cold build // Zero leaks"}),
        }

    def __init__(self, *args, user: User | None = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["pinned_post"].queryset = Post.objects.filter(author=user, is_hidden=False).order_by("-created_at")
            self.fields["pinned_post"].empty_label = "— Без закрепа —"

    def clean_custom_status(self) -> str:
        return self.cleaned_data.get("custom_status", "").strip()


class RecommendationSettingsForm(forms.ModelForm):
    preferred_tags = forms.ModelMultipleChoiceField(
        queryset=Tag.objects.none(),
        required=False,
        label="Интересующие теги",
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = User
        fields = ("recommendation_mode", "preferred_tags")
        labels = {
            "recommendation_mode": "Алгоритм рекомендаций",
        }

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.fields["preferred_tags"].queryset = Tag.objects.order_by("name")


class AppearanceSettingsForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("theme_choice", "layout_style", "snow_enabled")
        labels = {
            "theme_choice": "Цветовая тема",
            "layout_style": "Стиль расположения блоков",
            "snow_enabled": "Фоновый зимний снег",
        }


class PrivacySettingsForm(forms.ModelForm):
    class Meta:
        model = User
        fields = (
            "is_profile_private",
            "hide_online_status",
            "show_email_public",
            "allow_mentions",
            "allow_follows",
        )
        labels = {
            "is_profile_private": "Закрытый профиль (скрыть мои посты и статистику от других)",
            "hide_online_status": "Не показывать мой ник в списке «Сейчас в чате»",
            "show_email_public": "Показывать мой Email на странице профиля",
            "allow_mentions": "Получать уведомления об упоминаниях @username",
            "allow_follows": "Разрешить пользователям подписываться на меня",
        }
