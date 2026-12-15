import secrets

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.forms import (
    LoginForm,
    PremiumCustomizationForm,
    ProfileSettingsForm,
    RecommendationSettingsForm,
    RegisterForm,
)
from apps.accounts.models import User
from apps.accounts.oauth import (
    build_google_auth_url,
    exchange_google_code,
    get_google_redirect_uri,
    is_google_oauth_configured,
    resolve_or_create_google_user,
)
from apps.blog.models import Comment, Post, PostBookmark
from apps.core.ratelimit import check_rate_limit, get_client_ip


def register_view(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect("core:home")

    if request.method == "POST":
        ip = get_client_ip(request)
        allowed, _, retry_after = check_rate_limit("register", ip, limit=5, window_seconds=900)
        if not allowed:
            messages.error(request, f"Слишком много регистраций с вашего IP. Повторите через {retry_after} сек.")
            return render(
                request,
                "accounts/register.html",
                {"form": RegisterForm(), "google_enabled": is_google_oauth_configured()},
                status=429,
            )

        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Аккаунт создан. Добро пожаловать в v1forum.")
            return redirect("core:home")
    else:
        form = RegisterForm()

    return render(
        request,
        "accounts/register.html",
        {"form": form, "google_enabled": is_google_oauth_configured()},
    )


def login_view(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect("core:home")

    next_url = request.GET.get("next") or request.POST.get("next") or ""

    if request.method == "POST":
        form = LoginForm(request.POST)
        ip = get_client_ip(request)
        raw_username = request.POST.get("username", "").strip()[:24]
        ip_allowed, _, ip_retry = check_rate_limit("login_ip", ip, limit=25, window_seconds=300)
        user_allowed, _, user_retry = check_rate_limit("login", f"{ip}:{raw_username.lower()}", limit=5, window_seconds=300)
        if not ip_allowed or not user_allowed:
            wait_s = max(ip_retry, user_retry)
            messages.error(request, f"Превышен лимит попыток входа. Подождите {wait_s} сек.")
            return render(
                request,
                "accounts/login.html",
                {"form": form, "next": next_url, "google_enabled": is_google_oauth_configured()},
                status=429,
            )

        if form.is_valid():
            username = form.cleaned_data["username"].strip()
            password = form.cleaned_data["password"]
            user = authenticate(request, username=username, password=password)
            if user is None:
                messages.error(request, "Неверный логин или пароль.")
            elif user.is_banned:
                reason = user.ban_reason or "Нарушение правил сообщества."
                messages.error(request, f"Аккаунт заблокирован: {reason}")
            else:
                login(request, user)
                if next_url and url_has_allowed_host_and_scheme(
                    next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
                ):
                    return redirect(next_url)
                return redirect("core:home")
    else:
        form = LoginForm()

    return render(
        request,
        "accounts/login.html",
        {"form": form, "next": next_url, "google_enabled": is_google_oauth_configured()},
    )


def google_login_view(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect("core:home")
    if not is_google_oauth_configured():
        messages.error(request, "Google OAuth не настроен в переменных окружения.")
        return redirect("accounts:login")
    return redirect(build_google_auth_url(request))


def google_callback_view(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect("core:home")
    if not is_google_oauth_configured():
        messages.error(request, "Google OAuth не настроен.")
        return redirect("accounts:login")

    ip = get_client_ip(request)
    allowed, _, retry_after = check_rate_limit("google_oauth", ip, limit=15, window_seconds=300)
    if not allowed:
        messages.error(request, f"Слишком много попыток OAuth-входа. Подождите {retry_after} сек.")
        return redirect("accounts:login")

    expected_state = request.session.pop("google_oauth_state", "")
    received_state = request.GET.get("state", "")
    if not expected_state or not received_state or not secrets.compare_digest(expected_state, received_state):
        messages.error(request, "Ошибка проверки состояния OAuth (CSRF protection).")
        return redirect("accounts:login")

    if request.GET.get("error"):
        messages.error(request, "Вход через Google отменён.")
        return redirect("accounts:login")

    code = request.GET.get("code", "").strip()
    if not code:
        messages.error(request, "Отсутствует код авторизации Google.")
        return redirect("accounts:login")

    userinfo = exchange_google_code(code, get_google_redirect_uri(request))
    if not userinfo:
        messages.error(request, "Не удалось получить профиль от Google OAuth.")
        return redirect("accounts:login")

    user, err = resolve_or_create_google_user(userinfo)
    if err or user is None:
        messages.error(request, err or "Ошибка входа через Google.")
        return redirect("accounts:login")

    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    messages.success(request, f"Вход через Google выполнен: @{user.username}")
    return redirect("core:home")


@require_POST
def logout_view(request: HttpRequest) -> HttpResponse:
    logout(request)
    messages.info(request, "Вы вышли из системы.")
    return redirect("core:home")


def profile_view(request: HttpRequest, username: str) -> HttpResponse:
    profile_user = get_object_or_404(User.objects.select_related("pinned_post"), username=username)
    posts = (
        Post.objects.filter(author=profile_user, is_hidden=False)
        .select_related("author")
        .prefetch_related("tags")
        .order_by("-created_at")[:20]
    )
    comments_count = Comment.objects.filter(author=profile_user, is_hidden=False).count()
    posts_count = Post.objects.filter(author=profile_user, is_hidden=False).count()

    is_own_profile = request.user.is_authenticated and request.user.pk == profile_user.pk
    bookmarks = []
    if is_own_profile:
        bookmarks = (
            PostBookmark.objects.filter(user=profile_user, post__is_hidden=False)
            .select_related("post", "post__author")
            .order_by("-created_at")[:12]
        )

    return render(
        request,
        "accounts/profile.html",
        {
            "profile_user": profile_user,
            "pinned_post": profile_user.active_pinned_post,
            "posts": posts,
            "posts_count": posts_count,
            "comments_count": comments_count,
            "is_own_profile": is_own_profile,
            "bookmarks": bookmarks,
        },
    )


def _password_form_for_user(user: User, data=None):
    if user.has_usable_password():
        return PasswordChangeForm(user=user, data=data)
    return SetPasswordForm(user=user, data=data)


@login_required
def settings_view(request: HttpRequest) -> HttpResponse:
    user: User = request.user
    profile_form = ProfileSettingsForm(instance=user)
    premium_form = PremiumCustomizationForm(instance=user, user=user)
    recommendation_form = RecommendationSettingsForm(instance=user)
    password_form = _password_form_for_user(user)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "profile":
            old_username = user.username
            profile_form = ProfileSettingsForm(request.POST, request.FILES, instance=user)
            if profile_form.is_valid():
                new_username = profile_form.cleaned_data["username"]
                if new_username != old_username:
                    allowed, _, retry_after = check_rate_limit("change_username", str(user.pk), limit=3, window_seconds=3600)
                    if not allowed:
                        messages.error(request, f"Смена юзернейма ограничена. Попробуйте через {retry_after} сек.")
                        return render(
                            request,
                            "accounts/settings.html",
                            {
                                "profile_form": profile_form,
                                "premium_form": premium_form,
                                "recommendation_form": recommendation_form,
                                "password_form": password_form,
                            },
                            status=429,
                        )

                updated_user = profile_form.save(commit=False)
                uploaded_avatar = profile_form.cleaned_data.get("avatar_upload")
                clear_avatar = profile_form.cleaned_data.get("clear_avatar")

                if clear_avatar:
                    if updated_user.avatar:
                        updated_user.avatar.delete(save=False)
                    updated_user.avatar = None
                    updated_user.avatar_url = ""
                elif uploaded_avatar is not None:
                    if updated_user.avatar:
                        updated_user.avatar.delete(save=False)
                    updated_user.avatar = uploaded_avatar

                updated_user.save()
                messages.success(request, "Профиль и аватар обновлены.")
                return redirect("accounts:settings")

        elif action == "password":
            allowed, _, retry_after = check_rate_limit("change_password", str(user.pk), limit=5, window_seconds=600)
            if not allowed:
                messages.error(request, f"Слишком много попыток смены пароля. Подождите {retry_after} сек.")
                return redirect("accounts:settings")

            password_form = _password_form_for_user(user, data=request.POST)
            if password_form.is_valid():
                password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Пароль успешно обновлён.")
                return redirect("accounts:settings")

        elif action == "recommendations":
            recommendation_form = RecommendationSettingsForm(request.POST, instance=user)
            if recommendation_form.is_valid():
                recommendation_form.save()
                messages.success(request, "Настройки рекомендаций сохранены.")
                return redirect("accounts:settings")

        elif action == "premium":
            if not user.is_premium_active:
                messages.error(request, "Кастомизация доступна только с активной подпиской Premium.")
                return redirect("gamification:shop")
            premium_form = PremiumCustomizationForm(request.POST, instance=user, user=user)
            if premium_form.is_valid():
                premium_form.save()
                messages.success(request, "Premium-оформление сохранено.")
                return redirect("accounts:settings")

    return render(
        request,
        "accounts/settings.html",
        {
            "profile_form": profile_form,
            "premium_form": premium_form,
            "recommendation_form": recommendation_form,
            "password_form": password_form,
        },
    )


@login_required
@require_POST
def pin_post_view(request: HttpRequest, slug: str) -> HttpResponse:
    user: User = request.user
    if not user.is_premium_active:
        messages.error(request, "Закреплять статьи в профиле можно только с Premium.")
        return redirect("gamification:shop")

    post = get_object_or_404(Post, slug=slug, author=user, is_hidden=False)
    if user.pinned_post_id == post.pk:
        user.pinned_post = None
        messages.info(request, "Статья откреплена от профиля.")
    else:
        user.pinned_post = post
        messages.success(request, "Статья закреплена в вашем профиле.")
    user.save(update_fields=["pinned_post"])
    return redirect("blog:detail", slug=post.slug)


def banned_view(request: HttpRequest) -> HttpResponse:
    return render(request, "accounts/banned.html")
