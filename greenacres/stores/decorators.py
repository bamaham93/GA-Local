"""
Authorization decorators and mixins for Management-group access control.

These utilities enforce server-side restrictions for views that should only
be accessible to members of the "Management" Django group.

Usage — function-based views::

    from stores.decorators import management_required

    @management_required
    def my_view(request):
        ...

Usage — class-based views::

    from stores.decorators import ManagementRequiredMixin

    class MyView(ManagementRequiredMixin, View):
        ...

Behavior:
- Unauthenticated users are redirected to the login page (then back to the
  original URL after a successful login).
- Authenticated users who are not in the "Management" group receive a
  403 Forbidden response.
"""
from __future__ import annotations

from functools import wraps

from django.contrib.auth import REDIRECT_FIELD_NAME
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from .helpers import is_management


def management_required(view_func):
    """
    Decorator for function-based views that restricts access to members of
    the "Management" Django group.

    Unauthenticated users are redirected to the configured login URL.
    Authenticated non-management users receive a ``403 Forbidden`` response.
    """

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(
                request.get_full_path(),
                redirect_field_name=REDIRECT_FIELD_NAME,
            )
        if not is_management(request.user):
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return _wrapped_view


class ManagementRequiredMixin:
    """
    Mixin for class-based views that restricts access to members of the
    "Management" Django group.

    Unauthenticated users are redirected to the configured login URL.
    Authenticated non-management users receive a ``403 Forbidden`` response.
    """

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(
                request.get_full_path(),
                redirect_field_name=REDIRECT_FIELD_NAME,
            )
        if not is_management(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
