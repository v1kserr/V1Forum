import time
from typing import Tuple

from django.core.cache import cache
from django.http import HttpRequest


def get_client_ip(request: HttpRequest) -> str:
    """Extracts client IP safely; uses REMOTE_ADDR by default to prevent header spoofing."""
    return request.META.get("REMOTE_ADDR", "unknown")


def check_rate_limit(scope: str, identifier: str, limit: int, window_seconds: int) -> Tuple[bool, int, int]:
    """
    Atomic fixed-window counter stored in Django cache.
    Returns (allowed, remaining, retry_after_seconds).
    """
    now = int(time.time())
    bucket = now // window_seconds
    cache_key = f"rl:{scope}:{identifier}:{bucket}"
    if cache.add(cache_key, 1, timeout=window_seconds + 2):
        return True, max(0, limit - 1), 0

    try:
        new_val = cache.incr(cache_key)
    except ValueError:
        cache.set(cache_key, 1, timeout=window_seconds + 2)
        return True, max(0, limit - 1), 0

    if new_val > limit:
        retry_after = ((bucket + 1) * window_seconds) - now
        return False, 0, max(1, retry_after)
    return True, max(0, limit - new_val), 0
