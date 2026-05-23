from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET


def _clean_service_type(service_type: str) -> str:
    service_type = service_type.strip()
    if not service_type.endswith("."):
        service_type = f"{service_type}."
    return service_type


@login_not_required
@require_GET
def health_view(request):
    """Public health endpoint for LAN service discovery clients."""
    service_type = _clean_service_type(settings.CROSSCUT_DISCOVERY_SERVICE_TYPE)
    data = {
        "status": "ok",
        "app": settings.CROSSCUT_DISCOVERY_APP,
        "env": settings.CROSSCUT_DISCOVERY_ENV,
        "version": str(getattr(settings, "BUILD_NUMBER", "000000")),
        "service": {
            "name": settings.CROSSCUT_DISCOVERY_SERVICE_NAME,
            "type": service_type,
            "health_path": settings.CROSSCUT_DISCOVERY_HEALTH_PATH,
        },
    }
    return JsonResponse(data)
