from __future__ import annotations

from django.conf import settings

from stores.helpers import is_management
from stores.nav_links import get_nav_links_for_user


def build_info(request):
    build_number = str(getattr(settings, "BUILD_NUMBER", "000000")).strip()
    if build_number.isdigit():
        build_number = build_number.zfill(6)
    return {"build_number": build_number}


def feature_flags(request):
    return {
        "ENABLE_CONFIG_VALIDATION_LAB": bool(
            getattr(settings, "ENABLE_CONFIG_VALIDATION_LAB", False)
        )
    }


def user_roles(request):
    """Inject role-based booleans and filtered nav links into every template context."""
    return {
        "is_management": is_management(request.user),
        "management_nav_links": get_nav_links_for_user(request.user),
    }


def operational_process(request):
    """Inject the authenticated user's CrossCut lifecycle strip data."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}

    from inventory.services.operational_process import build_operational_process_stages

    return {
        "operational_process_stages": build_operational_process_stages(request),
    }
