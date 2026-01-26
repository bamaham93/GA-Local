"""
Search views for quick shed lookup.
"""

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import redirect, render

from .models import Shed


@login_required
def search_sheds(request):
    """
    Quick search for sheds by serial, customer code, or load number.
    - If single result: redirect to shed detail/edit page
    - If multiple results: show results list
    - If no results: show message with link to Inventory Explorer
    """
    query = request.GET.get("q", "").strip()

    if not query:
        return render(
            request,
            "inventory/search_results.html",
            {
                "title": "Search Sheds",
                "query": query,
                "results": [],
                "count": 0,
                "show_empty": True,
            },
        )

    # Search across serial, customer_code, and load number
    # Support formats like "2024-5", "5", "Load 5", etc.
    results = Shed.objects.filter(
        Q(serial__icontains=query)
        | Q(customer_code__icontains=query)
        | Q(load__load_number__icontains=query)
        | Q(load__year__icontains=query)
    ).select_related("load", "reviewed_by_1", "reviewed_by_2").prefetch_related("options")

    # Order by status priority (inventory first, then others)
    results = results.order_by("-status", "serial")

    count = results.count()

    # Smart redirect: if exactly one result, go directly to edit page
    if count == 1:
        shed = results.first()
        return redirect("edit_shed", shed_id=shed.id)

    # Multiple results or no results: show search results page
    return render(
        request,
        "inventory/search_results.html",
        {
            "title": f"Search Results for '{query}'",
            "query": query,
            "results": results[:50],  # Limit to 50 results
            "count": count,
            "show_empty": False,  # We have a query, so not empty state
        },
    )
