from django.contrib.auth.decorators import login_not_required
from django.conf import settings
from django.http import JsonResponse


@login_not_required
def health_view(request):
    """Public health endpoint for LAN service discovery clients."""
    data = {
        "status": "ok",
        "app": settings.CROSSCUT_DISCOVERY_APP,
        "env": settings.CROSSCUT_DISCOVERY_ENV,
        "version": str(getattr(settings, "BUILD_NUMBER", "000000")),
        "service": {
            "name": settings.CROSSCUT_DISCOVERY_SERVICE_NAME,
            "type": settings.CROSSCUT_DISCOVERY_SERVICE_TYPE,
            "health_path": settings.CROSSCUT_DISCOVERY_HEALTH_PATH,
        },
    }
    return JsonResponse(data)
