from typing import Any, Dict

from django.conf import settings
from django.http import HttpRequest


def _compute_static_version() -> str:
    static_dir = settings.BASE_DIR / "static"
    if not static_dir.is_dir():
        return "1"
    mtimes = [int(p.stat().st_mtime) for p in static_dir.rglob("*") if p.is_file()]
    return str(max(mtimes)) if mtimes else "1"


_STATIC_VERSION = _compute_static_version()


def site_context(request: HttpRequest) -> Dict[str, Any]:
    """Provides global UI, SEO canonical, static cache-buster, and CSP nonce context."""
    if request.path.startswith("/admin/"):
        return {}
    context: Dict[str, Any] = {
        "site_name": "v1forum",
        "csp_nonce": getattr(request, "csp_nonce", ""),
        "canonical_url": request.build_absolute_uri(request.path),
        "static_v": _STATIC_VERSION,
    }
    if request.user.is_authenticated:
        context["user_is_premium"] = request.user.is_premium_active
        context["snow_enabled"] = request.user.snow_enabled
    else:
        context["user_is_premium"] = False
        context["snow_enabled"] = True
    return context
