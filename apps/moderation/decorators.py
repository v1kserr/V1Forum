from functools import wraps
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest


def moderator_required(view_func):
    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        if not request.user.is_authenticated or not request.user.is_admin_access:
            raise PermissionDenied("Доступ к админ-панели разрешён только администраторам.")
        return view_func(request, *args, **kwargs)

    return _wrapped
