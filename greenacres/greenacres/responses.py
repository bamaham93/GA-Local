from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect


def save_response(request, return_to, message, *, error=False, values=None):
    """Inline feedback for auto-saving forms, redirects for ordinary submissions.

    ``values`` holds stored field values that may differ from what was posted, so
    the page can show what was actually saved.
    """
    if request.headers.get("Accept") == "application/json":
        return JsonResponse(
            {"message": message, "values": values or {}}, status=400 if error else 200
        )
    (messages.error if error else messages.success)(request, message)
    return redirect(return_to)


def form_errors(form):
    """Flatten form errors into one sentence-like string for inline feedback."""
    return " ".join(
        error if name == "__all__" else f"{form[name].label}: {error}"
        for name, errors in form.errors.items()
        for error in errors
    )
