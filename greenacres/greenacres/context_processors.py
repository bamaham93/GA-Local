from __future__ import annotations

from django.conf import settings


def build_info(request):
    return {"build_number": getattr(settings, "BUILD_NUMBER", "dev")}
