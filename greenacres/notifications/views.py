from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.urls import NoReverseMatch, reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .services import NotificationService


@login_required
def get_notifications(request):
    """
    API endpoint to fetch active notifications for the current user.

    Returns JSON array of notifications.
    """
    notifications = NotificationService.get_active(user=request.user)

    data = []
    for notif in notifications:
        action_url = None
        if (
            notif.category == "load_validation"
            and notif.object_id
            and notif.content_type
            and notif.content_type.model == "truckload"
        ):
            try:
                action_url = reverse("review_load", args=[notif.object_id])
            except NoReverseMatch:
                action_url = None
        elif notif.category == "loading_brief_due" and notif.object_id:
            action_url = reverse("loading_brief", args=[notif.object_id])
        elif (
            notif.category.startswith("duplicate_serial_")
            and notif.object_id
            and notif.content_type
        ):
            try:
                if notif.content_type.model == "shed":
                    action_url = reverse("edit_shed", args=[notif.object_id])
                elif notif.content_type.model == "shadestructure":
                    action_url = reverse("edit_shade_structure", args=[notif.object_id])
            except NoReverseMatch:
                action_url = None

        data.append(
            {
                "id": notif.id,
                "message": notif.message,
                "severity": notif.severity,
                "category": notif.category,
                "created_at": notif.created_at.isoformat(),
                "action_url": action_url,
            }
        )

    return JsonResponse({"notifications": data})


@login_required
@require_http_methods(["POST"])
@csrf_exempt
def dismiss_notification(request, notification_id):
    """
    API endpoint to dismiss a notification.

    POST /notifications/<id>/dismiss/
    """
    success = NotificationService.dismiss(notification_id)

    if success:
        return JsonResponse({"status": "success", "message": "Notification dismissed"})
    else:
        return JsonResponse(
            {"status": "error", "message": "Notification not found"}, status=404
        )
