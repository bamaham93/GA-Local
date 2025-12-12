# schedule/permissions.py

from django.core.exceptions import PermissionDenied


def require_staff(user) -> None:
    """
    Enforce Django's built-in staff flag for privileged calendar actions.

    Use this for all create/update/delete endpoints (including HTMX fragments),
    so the server is always the source of truth for access control.
    """
    if not getattr(user, "is_staff", False):
        raise PermissionDenied
