from typing import Any, Dict

from django.http import HttpRequest


def site_context(request: HttpRequest) -> Dict[str, Any]:
    """Provides global UI, SEO canonical, and CSP nonce context."""
    if request.path.startswith("/admin/"):
        return {}
    context: Dict[str, Any] = {
        "site_name": "v1forum",
        "csp_nonce": getattr(request, "csp_nonce", ""),
        "canonical_url": request.build_absolute_uri(request.path),
    }
    if request.user.is_authenticated:
        context["user_is_premium"] = request.user.is_premium_active
        context["snow_enabled"] = request.user.snow_enabled
    else:
        context["user_is_premium"] = False
        context["snow_enabled"] = True
    return context
