from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from stores.helpers import is_management

from leadtime.models import LeadTime, Manufacturer
from reference.models import VendorLink
from inventory.models import Shed

from .lead_time_calculator import (
    add_timeline_positions,
    build_calendar_months,
    calculate_lead_time_row,
)
from .models import (
    DeliveryPriceGroup,
    SitePrepType,
    ZipDeliveryRate,
    ZipSitePrepSurcharge,
)
from .site_prep_pricing import calculate_site_prep_price


DELIVERY_RATE_METADATA = {
    "furniture_no_setup": {
        "tooltip": "Used for outdoor furniture delivery without on-site setup.",
    },
    "furniture_with_setup": {
        "tooltip": "Includes delivery plus on-site setup for outdoor furniture.",
    },
    "wide_6_8": {
        "tooltip": "Standard delivery pricing for 6' to 8' wide structures.",
    },
    "wide_10_12": {
        "tooltip": "Standard delivery pricing for 10' to 12' wide structures.",
    },
    "wide_14": {
        "tooltip": "Standard delivery pricing for 14' wide structures when access allows.",
    },
    "bos": {
        "label": "Build On Site",
        "tooltip": "Used when a fully assembled shed cannot be delivered into place.",
    },
    "gazebo": {
        "tooltip": "Delivery pricing for gazebo structures.",
    },
    "pavilion": {
        "tooltip": "Delivery pricing for pavilion structures.",
    },
    "double_delivery": {
        "tooltip": "Used when two delivery trips or combined handling are required.",
    },
    "playset_with_setup": {
        "tooltip": "Includes delivery plus setup for playsets.",
    },
    "mule_delivery": {
        "tooltip": "Used when standard truck or trailer access is limited.",
    },
}

FIXED_COST_ITEMS = [
    {
        "code": "SOR4",
        "label": "4x4 Ramp",
        "tooltip": "Used when a ramp is needed for a 3' shed door.",
        "value": "See EBMS",
        "status_class": "warning",
        "status_tooltip": "Check EBMS for current pricing and complete the sale there.",
    },
    {
        "code": "SOR5",
        "label": "4x5 Ramp",
        "tooltip": "Used when a ramp is needed for a 5' shed door.",
        "value": "See EBMS",
        "status_class": "warning",
        "status_tooltip": "Check EBMS for current pricing and complete the sale there.",
    },
    {
        "code": "SOR6",
        "label": "5x5 Ramp",
        "tooltip": "Used when a ramp is needed for a 6' shed door.",
        "value": "See EBMS",
        "status_class": "warning",
        "status_tooltip": "Check EBMS for current pricing and complete the sale there.",
    },
    {
        "code": "SOR8",
        "label": "8' Ramp",
        "tooltip": "Used when a larger ramp is needed for garage-style access.",
        "value": "See EBMS",
        "status_class": "warning",
        "status_tooltip": "Check EBMS for current pricing and complete the sale there.",
    },
    {
        "code": "SITEF",
        "label": "Remove/Replace Fence Post",
        "tooltip": "Used when one fence post must be removed and replaced for delivery access.",
        "value": "$97.00",
        "status_class": "success",
    },
    {
        "code": "GSITESCB08",
        "label": "Blocks for 6' & 8' wide",
        "tooltip": "Concrete blocks used to level 6' and 8' wide structures when site conditions require them.",
        "value": "$97.00",
        "status_class": "success",
    },
    {
        "code": "GSITESCB10",
        "label": "Blocks for 10' wide",
        "tooltip": "Concrete blocks used to level 10' wide structures when site conditions require them.",
        "value": "$97.00",
        "status_class": "success",
    },
    {
        "code": "GSITESCB12",
        "label": "Blocks for 12' wide",
        "tooltip": "Concrete blocks used to level 12' wide structures. Price scales with shed length.",
        "value": "$10 x length of shed",
        "status_class": "success",
    },
    {
        "code": "GSITES100",
        "label": "Standard Site Prep - Gravel",
        "tooltip": "Cost may vary by ZIP code, structure size, and site conditions.",
        "value": "See EBMS",
        "status_class": "warning",
        "status_tooltip": "Check EBMS for current pricing and complete the sale there.",
    },
]


def dashboard(request):
    return render(request, "pos/dashboard.html", {"title": "POS Dashboard"})


def calculator(request):
    return render(request, "pos/calculator.html", {"title": "Calculator"})



CATEGORY_DEFINITIONS = (
    ("furniture", "Furniture"),
    ("sheds", "Sheds"),
    ("shade-structures", "Shade Structures"),
    ("misc", "Miscellaneous"),
)


def _category_calculator_groups(calculator_rows):
    grouped_rows = defaultdict(list)
    for row in calculator_rows:
        grouped_rows[row["manufacturer"].category].append(row)

    groups = []
    for slug, name in CATEGORY_DEFINITIONS:
        rows = grouped_rows[slug]
        valid_rows = [row for row in rows if row["valid"]]
        groups.append(
            {
                "slug": slug,
                "name": name,
                "rows": rows,
                "best": (
                    min(valid_rows, key=lambda row: row["earliest_arrival"])
                    if valid_rows
                    else None
                ),
                "worst": (
                    max(valid_rows, key=lambda row: row["latest_arrival"])
                    if valid_rows
                    else None
                ),
            }
        )
    return groups



def _vendor_cards(request, starting_date):
    vendors = (
        VendorLink.objects.filter(
            Q(manufacturer__isnull=True) | Q(manufacturer__active=True)
        )
        .select_related("manufacturer")
        .prefetch_related("manufacturer__lead_times")
    )
    if not is_management(request.user):
        vendors = vendors.filter(management_only=False)

    cards = []
    for vendor in vendors:
        eta_rows = []
        if vendor.manufacturer:
            lead_times = sorted(
                vendor.manufacturer.lead_times.all(),
                key=lambda lead_time: lead_time.product_line,
            )
            eta_rows = [
                calculate_lead_time_row(lead_time, starting_date)
                for lead_time in lead_times
            ]
        cards.append({"vendor": vendor, "eta_rows": eta_rows})
    return cards


def lead_time_calculator(request):
    starting_date = timezone.localdate()
    active_tab = request.GET.get("tab", "calculator")
    if active_tab not in {"calculator", "vendor-links"}:
        active_tab = "calculator"
    date_error = ""
    requested_date = request.GET.get("date", "").strip()
    if requested_date:
        try:
            starting_date = date.fromisoformat(requested_date)
        except ValueError:
            date_error = "Enter a valid calculation date. Today's date is shown instead."

    lead_times = (
        LeadTime.objects.filter(manufacturer__active=True)
        .select_related("manufacturer")
        .order_by("manufacturer__name", "product_line")
    )
    calculator_rows = [
        calculate_lead_time_row(lead_time, starting_date) for lead_time in lead_times
    ]
    add_timeline_positions(calculator_rows, starting_date)

    next_order_manufacturers = Manufacturer.objects.none()
    management_lead_times = LeadTime.objects.none()
    if is_management(request.user):
        next_order_manufacturers = Manufacturer.objects.filter(
            active=True, next_order_date__isnull=False
        ).order_by("name")
        management_lead_times = lead_times

    return render(
        request,
        "pos/lead_time_calculator.html",
        {
            "title": "Lead Time Calculator",
            "starting_date": starting_date,
            "active_tab": active_tab,
            "vendor_cards": _vendor_cards(request, starting_date),
            "date_error": date_error,
            "calculator_rows": calculator_rows,
            "category_groups": _category_calculator_groups(calculator_rows),
            "next_order_manufacturers": next_order_manufacturers,
            "management_lead_times": management_lead_times,
            "calculator_return_url": (
                f"{reverse('pos:lead_time_calculator')}?tab=calculator&date="
                f"{starting_date.isoformat()}"
            ),
            "calendar_months": build_calendar_months(calculator_rows, starting_date),
        },
    )


def delivery_calculator(request):
    context = _delivery_calculator_context(request)
    context.update(
        {
            "title": "Delivery & Shed Calculator",
            "fixed_cost_items": FIXED_COST_ITEMS,
        }
    )
    return render(request, "pos/delivery_calculator.html", context)


def delivery_calculator_results(request):
    """Return every calculation currently supported by the entered fields."""
    return render(
        request,
        "pos/partials/delivery_calculator_results.html",
        _delivery_calculator_context(request),
    )


def _delivery_calculator_context(request):
    zip_code = request.GET.get("zip", "").strip()
    selected_width = request.GET.get("width", "").strip()
    selected_length = request.GET.get("length", "").strip()
    rate = (
        ZipDeliveryRate.objects.select_related("delivery_price_group")
        .filter(zip_code=zip_code)
        .first()
        if zip_code
        else None
    )
    has_dimensions = bool(selected_width and selected_length)
    dimensions = _shed_dimensions(selected_width, selected_length) if has_dimensions else None
    delivery_rows = []
    if rate:
        delivery_rows = [
            {
                "label": DELIVERY_RATE_METADATA.get(field, {}).get("label", label),
                "tooltip": DELIVERY_RATE_METADATA.get(field, {}).get("tooltip", ""),
                "value": getattr(rate.delivery_price_group, field),
                "has_value": getattr(rate.delivery_price_group, field) is not None,
            }
            for label, field in DeliveryPriceGroup.price_fields()
        ]

    prep_rows = []
    if rate and dimensions:
        surcharges = {
            item.site_prep_type_id: item
            for item in ZipSitePrepSurcharge.objects.filter(
                zip_delivery_rate=rate,
                site_prep_type__active=True,
            ).select_related("site_prep_type")
        }
        for prep_type in SitePrepType.objects.filter(active=True).order_by("name"):
            surcharge = surcharges.get(prep_type.pk)
            prep_rows.append(
                {
                    "prep_type": prep_type,
                    "surcharge": surcharge.surcharge if surcharge else Decimal("0.00"),
                    "surcharge_is_set": surcharge is not None,
                    "pricing": calculate_site_prep_price(
                        prep_type,
                        selected_width,
                        selected_length,
                        surcharge.surcharge if surcharge else 0,
                    ),
                }
            )

    return {
        "zip_code": zip_code,
        "selected_width": selected_width,
        "selected_length": selected_length,
        "width_choices": Shed.Width.choices,
        "length_choices": Shed.Length.choices,
        "rate": rate,
        "delivery_rows": delivery_rows,
        "prep_rows": prep_rows,
        "dimensions": dimensions,
    }


def _shed_dimensions(width, length):
    """Return the measurements shared by delivery and site-prep pricing."""
    try:
        width_value = Decimal(str(width))
        length_value = Decimal(str(length))
    except (InvalidOperation, ValueError):
        return None
    if width_value <= 0 or length_value <= 0:
        return None
    return {
        "linear_feet": length_value,
        "perimeter": 2 * (length_value + width_value),
        "area": length_value * width_value,
    }


def zip_lookup(request):
    zip_code = request.GET.get("zip", "").strip()

    if not zip_code:
        return HttpResponse("")

    try:
        rate = ZipDeliveryRate.objects.select_related("delivery_price_group").get(
            zip_code=zip_code
        )
        rows = [
            {
                "label": DELIVERY_RATE_METADATA.get(field, {}).get("label", label),
                "tooltip": DELIVERY_RATE_METADATA.get(field, {}).get("tooltip", ""),
                "value": getattr(rate.delivery_price_group, field),
            }
            for label, field in DeliveryPriceGroup.price_fields()
        ]
    except ZipDeliveryRate.DoesNotExist:
        rate = None
        rows = []

    return render(
        request,
        "pos/partials/zip_lookup_results.html",
        {"zip_code": zip_code, "rate": rate, "rows": rows},
    )
