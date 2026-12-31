"""The Clipboard Lookup panel in the navbar."""

from delivery.services.clipboard_lookup import lookup
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST


# POST keeps the copied text out of URLs, and so out of access logs and history.
@sensitive_post_parameters("clipboard_text")
@login_required
@never_cache
@require_POST
def clipboard_lookup(request):
    """Reads only. ``match`` is the candidate chosen when several records fit."""
    result = lookup(
        request.user,
        request.POST.get("clipboard_text", ""),
        request.POST.get("match", ""),
    )
    return render(
        request, "delivery/includes/clipboard_lookup_result.html", {"result": result}
    )
