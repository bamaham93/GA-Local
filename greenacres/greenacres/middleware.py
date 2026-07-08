from django.conf import settings
from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import resolve, reverse


class LoginRequiredByDefaultMiddleware:
    """Require authentication for site views unless explicitly allowed."""

    public_url_names = {
        "login",
        "password_reset",
        "password_reset_done",
        "password_reset_confirm",
        "password_reset_complete",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.user.is_authenticated and self._is_staff_only_request(request):
            return HttpResponseForbidden()

        if request.user.is_authenticated or self._is_public_request(request):
            return None

        login_url = settings.LOGIN_URL
        return redirect(f"{login_url}?next={request.get_full_path()}")

    def _is_staff_only_request(self, request):
        return request.path_info.startswith("/wiki/") and not request.user.is_staff

    def _is_public_request(self, request):
        path = request.path_info
        static_url = getattr(settings, "STATIC_URL", "")

        if static_url and path.startswith(f"/{static_url.lstrip('/')}"):
            return True
        if path.startswith("/admin/"):
            return True
        if path.startswith("/api/"):
            return True
        if path == reverse("login"):
            return True

        try:
            match = resolve(path)
        except Exception:
            return False

        return match.url_name in self.public_url_names
