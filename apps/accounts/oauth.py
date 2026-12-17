import json
import re
import secrets
from typing import Any, Dict, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.urls import reverse

from apps.accounts.models import User

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def is_google_oauth_configured() -> bool:
    return bool(settings.GOOGLE_OAUTH_CLIENT_ID and settings.GOOGLE_OAUTH_CLIENT_SECRET)


def get_google_redirect_uri(request) -> str:
    return request.build_absolute_uri(reverse("accounts:google_callback"))


def build_google_auth_url(request) -> str:
    state = secrets.token_urlsafe(32)
    request.session["google_oauth_state"] = state
    params = {
        "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
        "redirect_uri": get_google_redirect_uri(request),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def exchange_google_code(code: str, redirect_uri: str) -> Optional[Dict[str, Any]]:
    body = urlencode(
        {
            "code": code,
            "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
            "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")

    token_req = Request(
        GOOGLE_TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urlopen(token_req, timeout=10) as resp:
            token_data = json.loads(resp.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        return None

    access_token = token_data.get("access_token")
    if not access_token:
        return None

    userinfo_req = Request(
        GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        method="GET",
    )
    try:
        with urlopen(userinfo_req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        return None


def _safe_avatar_url(raw_url: str) -> str:
    if isinstance(raw_url, str) and raw_url.startswith("https://lh3.googleusercontent.com/"):
        return raw_url[:500]
    return ""


def _generate_unique_username(email: str, name: str) -> str:
    seed = (email.split("@")[0] if "@" in email else name) or "user"
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", seed).strip("_")
    if len(cleaned) < 3:
        cleaned = f"dev_{cleaned}" if cleaned else "dev_user"
    base = cleaned[:19]
    candidate = base
    while User.objects.filter(username__iexact=candidate).exists():
        candidate = f"{base[:18]}_{secrets.token_hex(2)}"
    return candidate


def resolve_or_create_google_user(userinfo: Dict[str, Any]) -> Tuple[Optional[User], str]:
    sub = str(userinfo.get("sub", "")).strip()
    email = str(userinfo.get("email", "")).strip().lower()
    email_verified = bool(userinfo.get("email_verified"))
    name = str(userinfo.get("name", "")).strip()
    avatar = _safe_avatar_url(str(userinfo.get("picture", "")).strip())

    if not sub or not email or not email_verified:
        return None, "Google не подтвердил email-адрес аккаунта."

    user = User.objects.filter(google_sub=sub).first()
    if user is None:
        user = User.objects.filter(email__iexact=email).first()

    if user is not None:
        if user.is_currently_banned:
            return None, f"Аккаунт заблокирован: {user.ban_reason or 'Нарушение правил.'}"
        update_fields = []
        if not user.google_sub:
            user.google_sub = sub
            update_fields.append("google_sub")
        if avatar and not user.avatar_url:
            user.avatar_url = avatar
            update_fields.append("avatar_url")
        if update_fields:
            user.save(update_fields=update_fields)
        return user, ""

    username = _generate_unique_username(email, name)
    user = User(
        username=username,
        email=email,
        google_sub=sub,
        avatar_url=avatar,
        bio=name[:120] if name else "",
    )
    user.set_unusable_password()
    user.save()
    return user, ""


def link_google_account(user: User, userinfo: Dict[str, Any]) -> Tuple[bool, str]:
    sub = str(userinfo.get("sub", "")).strip()
    email_verified = bool(userinfo.get("email_verified"))
    avatar = _safe_avatar_url(str(userinfo.get("picture", "")).strip())

    if not sub or not email_verified:
        return False, "Google не подтвердил email-адрес этого аккаунта."

    if User.objects.filter(google_sub=sub).exclude(pk=user.pk).exists():
        return False, "Этот Google-аккаунт уже привязан к другому пользователю."

    user.google_sub = sub
    update_fields = ["google_sub"]
    if avatar and not user.avatar_url:
        user.avatar_url = avatar
        update_fields.append("avatar_url")
    user.save(update_fields=update_fields)
    return True, "Google-аккаунт успешно привязан к вашему профилю."
