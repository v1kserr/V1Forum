from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.notifications.models import Notification


@login_required
def notifications_list_view(request: HttpRequest) -> HttpResponse:
    items = (
        Notification.objects.filter(recipient=request.user)
        .select_related("actor")
        .order_by("-created_at")[:50]
    )
    unread_count = Notification.objects.filter(recipient=request.user, is_read=False).count()
    return render(
        request,
        "notifications/list.html",
        {
            "notifications": items,
            "unread_count": unread_count,
        },
    )


@login_required
@require_POST
def mark_read_view(request: HttpRequest, notif_id: int) -> HttpResponse:
    notif = get_object_or_404(Notification, pk=notif_id, recipient=request.user)
    if not notif.is_read:
        notif.is_read = True
        notif.save(update_fields=["is_read"])
    if notif.url and notif.url.startswith("/"):
        return redirect(notif.url)
    return redirect("notifications:list")


@login_required
@require_POST
def mark_all_read_view(request: HttpRequest) -> HttpResponse:
    Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
    return redirect("notifications:list")


@login_required
def unread_count_api(request: HttpRequest) -> JsonResponse:
    count = Notification.objects.filter(recipient=request.user, is_read=False).count()
    return JsonResponse({"unread_count": count})
