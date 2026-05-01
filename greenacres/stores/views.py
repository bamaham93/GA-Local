# Views are not used in Phase 1 of multi-store support.
from django.shortcuts import render

from .decorators import management_required


@management_required
def management_dashboard(request):
    """
    Minimal management-only landing page.

    Protected server-side by ``@management_required``; only members of the
    "Management" Django group can reach this view.  All others are either
    redirected to login (unauthenticated) or receive 403 (authenticated
    non-management users).
    """
    return render(
        request,
        "management/dashboard.html",
        {"title": "Management Dashboard"},
    )

