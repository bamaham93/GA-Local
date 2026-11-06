from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone

from pos.lead_time_calculator import calculate_lead_time_row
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

    starting_date = timezone.localdate()
    vendor_cards = []
    for vendor in vendors:
        eta_rows = []
        if vendor.manufacturer:
            lead_times = sorted(
                vendor.manufacturer.lead_times.all(), key=lambda lead_time: lead_time.product_line
            )
            eta_rows = [
                calculate_lead_time_row(lead_time, starting_date)
                for lead_time in lead_times
            ]
        vendor_cards.append({"vendor": vendor, "eta_rows": eta_rows})

    return render(
        request,
        "reference/vendor_links.html",
        {
            "title": "Vendor Links",
            "vendors": vendors,
            "vendor_cards": vendor_cards,
            "starting_date": starting_date,
        },
    )


def crosscut_overview(request):
    return redirect("/wiki/crosscut/how-crosscut-works/", permanent=True)
