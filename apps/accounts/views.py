import json
import secrets

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.contrib.sessions.models import Session
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.forms import (
    AppearanceSettingsForm,
    LoginForm,
    PremiumCustomizationForm,
    PrivacySettingsForm,
    ProfileSettingsForm,
    RecommendationSettingsForm,
    RegisterForm,
)
from apps.accounts.models import LoginAuditLog, User, UserFollow
from apps.accounts.oauth import (
    build_google_auth_url,
    exchange_google_code,
    get_google_redirect_uri,
    is_google_oauth_configured,
    link_google_account,
    resolve_or_create_google_user,
)
from apps.blog.models import Comment, Post, PostBookmark
from apps.core.ratelimit import check_rate_limit, get_client_ip
from apps.gamification.models import CoinTransaction
from apps.notifications.models import Notification
from apps.notifications.services import NotificationService


def _record_login_audit(
    request: HttpRequest,
    username_attempted: str,
    user: User | None,
    method: str,
    status: str,
    reason: str = "",
) -> None:
    LoginAuditLog.objects.create(
        user=user,
        username_attempted=(username_attempted or "-")[:64],
        ip_address=get_client_ip(request)[:64],
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:255],
        method=method,
        status=status,
        reason=reason[:120],
    )


def register_view(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect("core:home")

    if request.method == "POST":
        if request.POST.get("website_hp", "").strip():
            messages.error(request, "Проверка антибота не пройдена.")
            return render(
                request,
                "accounts/register.html",
                {"form": RegisterForm(), "google_enabled": is_google_oauth_configured()},
                status=400,
            )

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
            _record_login_audit(
                request,
                raw_username,
                None,
                LoginAuditLog.Method.PASSWORD,
                LoginAuditLog.Status.BLOCKED,
                "rate_limit",
            )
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
                matched = User.objects.filter(username=username).first()
                _record_login_audit(
                    request,
                    username,
                    matched,
                    LoginAuditLog.Method.PASSWORD,
                    LoginAuditLog.Status.FAILED,
                    "invalid_credentials",
                )
                messages.error(request, "Неверный логин или пароль.")
            else:
                if user.is_banned and user.banned_until and user.banned_until <= timezone.now():
                    user.is_banned = False
                    user.banned_until = None
                    user.ban_reason = ""
                    user.save(update_fields=["is_banned", "banned_until", "ban_reason"])
                if user.is_currently_banned:
                    reason = user.ban_reason or "Нарушение правил сообщества."
                    _record_login_audit(
                        request,
                        username,
                        user,
                        LoginAuditLog.Method.PASSWORD,
                        LoginAuditLog.Status.BLOCKED,
                        "banned",
                    )
                    messages.error(request, f"Аккаунт заблокирован: {reason}")
                else:
                    login(request, user)
                    _record_login_audit(
                        request,
                        user.username,
                        user,
                        LoginAuditLog.Method.PASSWORD,
                        LoginAuditLog.Status.SUCCESS,
                    )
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
    request.session["google_oauth_mode"] = "login"
    request.session.pop("google_oauth_user_id", None)
    return redirect(build_google_auth_url(request))


@login_required
def google_link_view(request: HttpRequest) -> HttpResponse:
    if not is_google_oauth_configured():
        messages.error(request, "Google OAuth не настроен на сервере.")
        return redirect("/accounts/settings/?tab=security")
    request.session["google_oauth_mode"] = "link"
    request.session["google_oauth_user_id"] = request.user.pk
    return redirect(build_google_auth_url(request))


@login_required
@require_POST
def google_unlink_view(request: HttpRequest) -> HttpResponse:
    user: User = request.user
    if not user.google_sub:
        messages.info(request, "Google-аккаунт не привязан.")
        return redirect("/accounts/settings/?tab=security")
    if not user.has_usable_password():
        messages.error(request, "Сначала установите пароль ниже, чтобы не потерять доступ к аккаунту.")
        return redirect("/accounts/settings/?tab=security")
    user.google_sub = None
    user.save(update_fields=["google_sub"])
    messages.success(request, "Google-аккаунт отвязан. Вы можете входить по логину и паролю.")
    return redirect("/accounts/settings/?tab=security")


def google_callback_view(request: HttpRequest) -> HttpResponse:
    mode = request.session.pop("google_oauth_mode", "login")
    link_user_id = request.session.pop("google_oauth_user_id", None)
    fallback_redirect = "/accounts/settings/?tab=security" if mode == "link" else "accounts:login"

    if mode != "link" and request.user.is_authenticated:
        return redirect("core:home")
    if mode == "link" and (not request.user.is_authenticated or request.user.pk != link_user_id):
        messages.error(request, "Сессия привязки Google недействительна. Повторите попытку.")
        return redirect("accounts:login")
    if not is_google_oauth_configured():
        messages.error(request, "Google OAuth не настроен.")
        return redirect(fallback_redirect)

    ip = get_client_ip(request)
    allowed, _, retry_after = check_rate_limit("google_oauth", ip, limit=15, window_seconds=300)
    if not allowed:
        messages.error(request, f"Слишком много попыток OAuth. Подождите {retry_after} сек.")
        return redirect(fallback_redirect)

    expected_state = request.session.pop("google_oauth_state", "")
    received_state = request.GET.get("state", "")
    if not expected_state or not received_state or not secrets.compare_digest(expected_state, received_state):
        messages.error(request, "Ошибка проверки состояния OAuth (CSRF protection).")
        return redirect(fallback_redirect)

    if request.GET.get("error"):
        messages.error(request, "Авторизация через Google отменена.")
        return redirect(fallback_redirect)

    code = request.GET.get("code", "").strip()
    if not code:
        messages.error(request, "Отсутствует код авторизации Google.")
        return redirect(fallback_redirect)

    userinfo = exchange_google_code(code, get_google_redirect_uri(request))
    if not userinfo:
        messages.error(request, "Не удалось получить профиль от Google OAuth.")
        return redirect(fallback_redirect)

    if mode == "link":
        ok, msg = link_google_account(request.user, userinfo)
        if ok:
            messages.success(request, msg)
        else:
            messages.error(request, msg)
        return redirect("/accounts/settings/?tab=security")

    user, err = resolve_or_create_google_user(userinfo)
    if err or user is None:
        _record_login_audit(
            request,
            str(userinfo.get("email", "google")),
            None,
            LoginAuditLog.Method.GOOGLE,
            LoginAuditLog.Status.BLOCKED if "заблокирован" in err else LoginAuditLog.Status.FAILED,
            err[:120],
        )
        messages.error(request, err or "Ошибка входа через Google.")
        return redirect("accounts:login")

    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    _record_login_audit(
        request,
        user.username,
        user,
        LoginAuditLog.Method.GOOGLE,
        LoginAuditLog.Status.SUCCESS,
    )
    messages.success(request, f"Вход через Google выполнен: @{user.username}")
    return redirect("core:home")


@require_POST
def logout_view(request: HttpRequest) -> HttpResponse:
    logout(request)
    messages.info(request, "Вы вышли из системы.")
    return redirect("core:home")


def profile_view(request: HttpRequest, username: str) -> HttpResponse:
    profile_user = get_object_or_404(User.objects.select_related("pinned_post"), username=username)
    is_own_profile = request.user.is_authenticated and request.user.pk == profile_user.pk
    can_view_full = is_own_profile or not profile_user.is_profile_private or (
        request.user.is_authenticated and request.user.is_admin_access
    )

    followers_count = UserFollow.objects.filter(following=profile_user).count()
    following_count = UserFollow.objects.filter(follower=profile_user).count()
    is_following = False
    if request.user.is_authenticated and not is_own_profile:
        is_following = UserFollow.objects.filter(follower=request.user, following=profile_user).exists()

    posts = []
    comments_count = 0
    posts_count = 0
    bookmarks = []
    if can_view_full:
        posts = (
            Post.objects.filter(author=profile_user, is_hidden=False, status=Post.Status.PUBLISHED)
            .select_related("author")
            .prefetch_related("tags")
            .order_by("-created_at")[:20]
        )
        comments_count = Comment.objects.filter(author=profile_user, is_hidden=False).count()
        posts_count = Post.objects.filter(author=profile_user, is_hidden=False, status=Post.Status.PUBLISHED).count()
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
            "pinned_post": profile_user.active_pinned_post if can_view_full else None,
            "posts": posts,
            "posts_count": posts_count,
            "comments_count": comments_count,
            "is_own_profile": is_own_profile,
            "can_view_full": can_view_full,
            "bookmarks": bookmarks,
            "followers_count": followers_count,
            "following_count": following_count,
            "is_following": is_following,
        },
    )


@login_required
@require_POST
def toggle_follow_view(request: HttpRequest, username: str) -> HttpResponse:
    allowed, _, retry_after = check_rate_limit("follow", str(request.user.pk), limit=30, window_seconds=60)
    if not allowed:
        messages.error(request, f"Слишком частые подписки. Подождите {retry_after} сек.")
        return redirect("accounts:profile", username=username)

    target = get_object_or_404(User, username=username, is_banned=False)
    if target.pk == request.user.pk:
        messages.error(request, "Нельзя подписаться на самого себя.")
        return redirect("accounts:profile", username=username)

    existing = UserFollow.objects.filter(follower=request.user, following=target).first()
    if existing:
        existing.delete()
        messages.info(request, f"Вы отписались от @{target.username}.")
    else:
        if not target.allow_follows:
            messages.error(request, "Пользователь запретил подписки на свой профиль.")
            return redirect("accounts:profile", username=username)
        UserFollow.objects.create(follower=request.user, following=target)
        NotificationService.notify(
            recipient=target,
            actor=request.user,
            notif_type=Notification.NotifType.SYSTEM,
            title=f"@{request.user.username} подписался на ваши публикации",
            url=f"/accounts/u/{request.user.username}/",
            deduplicate=True,
        )
        messages.success(request, f"Вы подписались на @{target.username}.")
    return redirect("accounts:profile", username=target.username)


def _password_form_for_user(user: User, data=None):
    if user.has_usable_password():
        return PasswordChangeForm(user=user, data=data)
    return SetPasswordForm(user=user, data=data)


@login_required
def settings_view(request: HttpRequest) -> HttpResponse:
    user: User = request.user
    profile_form = ProfileSettingsForm(instance=user)
    appearance_form = AppearanceSettingsForm(instance=user)
    privacy_form = PrivacySettingsForm(instance=user)
    premium_form = PremiumCustomizationForm(instance=user, user=user)
    recommendation_form = RecommendationSettingsForm(instance=user)
    password_form = _password_form_for_user(user)
    active_tab = request.GET.get("tab", "profile").strip()

    if request.method == "POST":
        action = request.POST.get("action", "profile")
        active_tab = action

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
                                "active_tab": "profile",
                                "profile_form": profile_form,
                                "appearance_form": appearance_form,
                                "privacy_form": privacy_form,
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
                return redirect("/accounts/settings/?tab=profile")

        elif action == "appearance":
            appearance_form = AppearanceSettingsForm(request.POST, instance=user)
            if appearance_form.is_valid():
                appearance_form.save()
                messages.success(request, "Тема и стиль отображения сохранены.")
                return redirect("/accounts/settings/?tab=appearance")

        elif action == "privacy":
            privacy_form = PrivacySettingsForm(request.POST, instance=user)
            if privacy_form.is_valid():
                privacy_form.save()
                messages.success(request, "Настройки конфиденциальности сохранены.")
                return redirect("/accounts/settings/?tab=privacy")

        elif action == "recommendations":
            recommendation_form = RecommendationSettingsForm(request.POST, instance=user)
            if recommendation_form.is_valid():
                recommendation_form.save()
                messages.success(request, "Настройки рекомендаций сохранены.")
                return redirect("/accounts/settings/?tab=recommendations")

        elif action == "password":
            allowed, _, retry_after = check_rate_limit("change_password", str(user.pk), limit=5, window_seconds=600)
            if not allowed:
                messages.error(request, f"Слишком много попыток смены пароля. Подождите {retry_after} сек.")
                return redirect("/accounts/settings/?tab=security")

            active_tab = "security"
            password_form = _password_form_for_user(user, data=request.POST)
            if password_form.is_valid():
                password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, "Пароль успешно обновлён.")
                return redirect("/accounts/settings/?tab=security")

        elif action == "premium":
            if not user.is_premium_active:
                messages.error(request, "Кастомизация доступна только с активной подпиской Premium.")
                return redirect("gamification:shop")
            premium_form = PremiumCustomizationForm(request.POST, instance=user, user=user)
            if premium_form.is_valid():
                premium_form.save()
                messages.success(request, "Premium-оформление сохранено.")
                return redirect("/accounts/settings/?tab=premium")

    return render(
        request,
        "accounts/settings.html",
        {
            "active_tab": active_tab,
            "google_enabled": is_google_oauth_configured(),
            "profile_form": profile_form,
            "appearance_form": appearance_form,
            "privacy_form": privacy_form,
            "premium_form": premium_form,
            "recommendation_form": recommendation_form,
            "password_form": password_form,
            "login_audits": LoginAuditLog.objects.filter(user=user)[:10],
        },
    )


class RateLimitedPasswordResetView(auth_views.PasswordResetView):
    template_name = "accounts/password_reset_form.html"
    email_template_name = "accounts/password_reset_email.txt"
    subject_template_name = "accounts/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")

    def post(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        ip = get_client_ip(request)
        allowed, _, retry_after = check_rate_limit("pwd_reset", ip, limit=5, window_seconds=900)
        if not allowed:
            messages.error(request, f"Слишком много запросов сброса пароля. Подождите {retry_after} сек.")
            return redirect("accounts:password_reset")
        return super().post(request, *args, **kwargs)


@login_required
@require_POST
def logout_other_sessions_view(request: HttpRequest) -> HttpResponse:
    current_key = request.session.session_key
    user_id_str = str(request.user.pk)
    removed = 0
    for session in Session.objects.filter(expire_date__gt=timezone.now()).exclude(session_key=current_key):
        data = session.get_decoded()
        if str(data.get("_auth_user_id", "")) == user_id_str:
            session.delete()
            removed += 1
    messages.success(request, f"Завершено других сессий: {removed}.")
    return redirect("/accounts/settings/?tab=security")


@login_required
def export_my_data_view(request: HttpRequest) -> HttpResponse:
    allowed, _, retry_after = check_rate_limit("export_data", str(request.user.pk), limit=3, window_seconds=600)
    if not allowed:
        messages.error(request, f"Слишком частый экспорт данных. Подождите {retry_after} сек.")
        return redirect("/accounts/settings/?tab=security")

    user: User = request.user
    payload = {
        "profile": {
            "username": user.username,
            "display_name": user.display_name,
            "email": user.email,
            "location": user.location,
            "bio": user.bio,
            "coins": user.coins,
            "streak_days": user.streak_days,
            "date_joined": user.date_joined.isoformat(),
        },
        "posts": [
            {
                "title": p.title,
                "slug": p.slug,
                "body_markdown": p.body_markdown,
                "created_at": p.created_at.isoformat(),
            }
            for p in Post.objects.filter(author=user).order_by("-created_at")
        ],
        "comments": [
            {
                "post_id": c.post_id,
                "body_markdown": c.body_markdown,
                "created_at": c.created_at.isoformat(),
            }
            for c in Comment.objects.filter(author=user).order_by("-created_at")
        ],
        "transactions": [
            {
                "amount": t.amount,
                "reason": t.reason,
                "created_at": t.created_at.isoformat(),
            }
            for t in CoinTransaction.objects.filter(user=user).order_by("-created_at")[:100]
        ],
    }
    response = HttpResponse(
        json.dumps(payload, ensure_ascii=False, indent=2),
        content_type="application/json; charset=utf-8",
    )
    response["Content-Disposition"] = 'attachment; filename="v1forum_export.json"'
    return response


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
