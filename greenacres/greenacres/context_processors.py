from __future__ import annotations

from django.conf import settings

from stores.helpers import is_management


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
    """Inject role-based booleans into every template context."""
    return {
        "is_management": is_management(request.user),
    }
