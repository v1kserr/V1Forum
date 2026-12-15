from typing import Any, Dict
from django.http import HttpRequest


def site_context(request: HttpRequest) -> Dict[str, Any]:
    """Provides lightweight global UI context without unnecessary queries on static/admin requests."""
    if request.path.startswith("/admin/"):
        return {}
    context: Dict[str, Any] = {
        "site_name": "v1forum",
    }
    if request.user.is_authenticated:
        context["user_is_premium"] = request.user.is_premium_active
        context["snow_enabled"] = request.user.snow_enabled
    else:
        context["user_is_premium"] = False
        context["snow_enabled"] = True
    return context
