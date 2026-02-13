from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.decorators import login_required
from .services import NotificationService


@login_required
def get_notifications(request):
    """
    API endpoint to fetch active notifications for the current user.
    
    Returns JSON array of notifications.
    """
    notifications = NotificationService.get_active(user=request.user)
    
    data = [
        {
            "id": notif.id,
            "message": notif.message,
            "severity": notif.severity,
            "category": notif.category,
            "created_at": notif.created_at.isoformat(),
        }
        for notif in notifications
    ]
    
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
            {"status": "error", "message": "Notification not found"},
            status=404
        )
