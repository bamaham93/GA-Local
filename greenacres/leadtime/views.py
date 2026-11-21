import re
from collections import defaultdict

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from stores.decorators import management_required
from stores.helpers import is_management

from .forms import LeadTimeForm, NextOrderDateForm
from .models import LeadTime, Manufacturer


CATEGORY_DEFINITIONS = (
    ("furniture", "Furniture"),
    ("sheds", "Sheds"),
    ("shade-structures", "Shade Structures"),
    ("misc", "Miscellaneous"),
)


def _lead_time_bound(item, bound):
    """Return a sortable approximate-day bound for a configured lead time."""
    match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", item.lead_time)
    if not match:
        return None

    amount = int(match.group(1 if bound == "best" else 2) or match.group(1))
    days_per_unit = {"days": 1, "wks": 7, "months": 30}
    return amount * days_per_unit.get(item.leadtime_units, 1)


def _category_estimates(items):
    sortable = [
        (item, _lead_time_bound(item, "best"), _lead_time_bound(item, "worst"))
        for item in items
    ]
    sortable = [
        entry for entry in sortable if entry[1] is not None and entry[2] is not None
    ]
    if not sortable:
        return {"best": None, "worst": None}
    return {
        "best": min(sortable, key=lambda entry: entry[1])[0],
        "worst": max(sortable, key=lambda entry: entry[2])[0],
    }


def leadtime_index(request):
    lead_times = (
        LeadTime.objects.filter(manufacturer__active=True)
        .select_related("manufacturer")
        .order_by("manufacturer__name", "product_line")
    )

    grouped = defaultdict(list)
    for item in lead_times:
        grouped[item.manufacturer.category].append(item)

    categories = []
    for slug, name in CATEGORY_DEFINITIONS:
        items = grouped[slug]
        manufacturers = defaultdict(list)
        for item in items:
            manufacturers[item.manufacturer].append(item)
        categories.append(
            {
                "slug": slug,
                "name": name,
                "manufacturers": dict(manufacturers),
                "estimates": _category_estimates(items),
            }
        )

    next_order_manufacturers = Manufacturer.objects.none()
    if is_management(request.user):
        next_order_manufacturers = Manufacturer.objects.filter(
            active=True, next_order_date__isnull=False
        ).order_by("name")

    return render(
        request,
        "leadtime/leadtime_index.html",
        {
            "categories": categories,
            "next_order_manufacturers": next_order_manufacturers,
        },
    )


@management_required
def update_next_order_date(request, manufacturer_id):
    manufacturer = get_object_or_404(
        Manufacturer,
        pk=manufacturer_id,
        active=True,
        next_order_date__isnull=False,
    )
    if request.method != "POST":
        return redirect("leadtime_index")

    form = NextOrderDateForm(request.POST, instance=manufacturer)
    if form.is_valid():
        form.save()
        messages.success(request, f"Updated {manufacturer.name}'s next order date.")
    else:
        messages.error(
            request, f"Could not update {manufacturer.name}'s next order date."
        )
    return _return_redirect(request)


def _return_redirect(request):
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
    return redirect("leadtime_index")


@management_required
def update_lead_time(request, lead_time_id):
    lead_time = get_object_or_404(
        LeadTime,
        pk=lead_time_id,
        manufacturer__active=True,
    )
    if request.method != "POST":
        return redirect("leadtime_index")

    form = LeadTimeForm(request.POST, instance=lead_time)
    if form.is_valid():
        form.save()
        messages.success(
            request,
            f"Updated {lead_time.manufacturer.name}'s {lead_time.product_line} lead time.",
        )
    else:
        messages.error(
            request,
            f"Could not update {lead_time.manufacturer.name}'s {lead_time.product_line} lead time.",
        )
    return _return_redirect(request)
