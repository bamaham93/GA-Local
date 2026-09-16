from django.db.models import Q
from django.shortcuts import redirect, render

from stores.helpers import is_management

from .models import VendorLink


def index(request):
    return redirect("/wiki/", permanent=True)


def ebms(request):
    return redirect("/wiki/ebms/", permanent=True)


def vendor_links(request):
    vendors = (
        VendorLink.objects.filter(
            Q(manufacturer__isnull=True) | Q(manufacturer__active=True)
        )
        .select_related("manufacturer")
        .prefetch_related("manufacturer__lead_times")
    )
    if not is_management(request.user):
        vendors = vendors.filter(management_only=False)
    return render(
        request,
        "reference/vendor_links.html",
        {"title": "Vendor Links", "vendors": vendors},
    )


def crosscut_overview(request):
    return redirect("/wiki/crosscut/how-crosscut-works/", permanent=True)
