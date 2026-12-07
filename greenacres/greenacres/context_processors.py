from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings

from stores.helpers import is_admin, is_management
from stores.nav_links import get_nav_links_for_user


def build_info(request):
    build_number = str(getattr(settings, "BUILD_NUMBER", "000000")).strip()
    if build_number.isdigit():
        build_number = build_number.zfill(6)
    return {
        "build_number": build_number,
        "static_asset_version": _static_asset_version(build_number),
    }


def _static_asset_version(build_number: str) -> str:
    if getattr(settings, "DEBUG", False):
        stylesheet_path = Path(settings.BASE_DIR) / "static" / "css" / "stylesheet.css"
        try:
            return str(int(stylesheet_path.stat().st_mtime))
        except OSError:
            pass
    return build_number


def environment_banner(request):
    """Expose the configured host role for a clear visual identity."""
    environment = _crosscut_environment()
    return {
        "crosscut_environment": environment,
        "crosscut_environment_label": environment.title(),
        "crosscut_is_production": environment == "production",
    }


def _crosscut_environment() -> str:
    configured = os.environ.get("CROSSCUT_ENVIRONMENT", "").strip().lower()
    if configured in {"development", "staging", "production"}:
        return configured
    return "development" if getattr(settings, "DEBUG", False) else "production"


def _environment_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def sentry_feedback(request):
    """Expose the public Sentry key used by the browser feedback loader.

    A Sentry DSN's username is its public client key, so it is safe to render
    in a page.  The loader is deliberately absent when error monitoring is
    not configured (the normal local-development and test setup).
    """
    dsn = str(getattr(settings, "SENTRY_DSN", "")).strip()
    public_key = urlparse(dsn).username if dsn else ""
    return {"sentry_feedback_public_key": public_key or ""}


def feature_flags(request):
    return {
        "ENABLE_CONFIG_VALIDATION_LAB": bool(
            getattr(settings, "ENABLE_CONFIG_VALIDATION_LAB", False)
        ),
        "ENABLE_REVIEW_TASK_HUB": _environment_bool(
            "ENABLE_REVIEW_TASK_HUB",
            default=_crosscut_environment() == "production",
        ),
    }


def user_roles(request):
    """Inject role-based booleans and filtered nav links into every template context."""
    user = getattr(request, "user", None)
    return {
        "is_management": is_management(user),
        "is_admin": is_admin(user),
        "management_nav_links": get_nav_links_for_user(user),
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
