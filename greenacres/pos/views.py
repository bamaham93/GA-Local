from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import REDIRECT_FIELD_NAME
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from stores.helpers import is_admin, is_management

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
    DeliveryGroupSitePrepSurcharge,
    SitePrepType,
    ZipDeliveryRate,
    ZipSitePrepSurcharge,
)
from .sale_calculator import MODES, SaleCalculatorForm
from .site_prep_pricing import calculate_site_prep_price


# Shed widths with a standard delivery rate. Double-wides are quoted separately.
DESIGNER_WIDTH_RATES = {
    "6": "wide_6_8",
    "8": "wide_6_8",
    "10": "wide_10_12",
    "12": "wide_10_12",
    "14": "wide_14",
}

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


def site_prep(request):
    """The slope tool is now the Designer's Site view. Old links and bookmarks still work."""
    return redirect(f"{reverse('shed-designer')}?view=site")


def dashboard(request):
    return render(request, "pos/dashboard.html", {"title": "POS Dashboard"})


@require_http_methods(["GET", "POST"])
def calculator(request):
    # Preserve the original scientific calculator URL and its default tab.
    return _calculator(request, default_mode="scientific")


@require_http_methods(["GET", "POST"])
def sale_calculator(request):
    return _calculator(request, default_mode="sale")


def _calculator(request, *, default_mode):
    mode = request.GET.get("mode", default_mode)
    if mode not in MODES and mode != "scientific":
        mode = "sale"
    form = None
    result = None
    if mode != "scientific":
        form = SaleCalculatorForm(
            request.POST if request.method == "POST" else None, mode=mode
        )
        result = form.result() if form.is_bound and form.is_valid() else None
    return render(
        request,
        "pos/sale_calculator.html",
        {
            "title": "Calculator",
            "modes": [(key, config[0]) for key, config in MODES.items()]
            + [("scientific", "Scientific calculator")],
            "mode": mode,
            "form": form,
            "result": result,
        },
    )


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


def designer_delivery_estimate(request):
    """The calculator's prices that apply to the shed in the 3D Designer."""
    context = _delivery_calculator_context(request)
    fields = {DESIGNER_WIDTH_RATES.get(context["selected_width"])}
    if request.GET.get("build_on_site"):
        fields.add("bos")
    context["designer_delivery_rows"] = [
        row for row in context["delivery_rows"] if row["field"] in fields
    ]
    return render(request, "pos/partials/designer_delivery_estimate.html", context)


def _delivery_calculator_context(request):
    zip_code = request.GET.get("zip", "").strip()
    selected_width = request.GET.get("width", "").strip()
    selected_length = request.GET.get("length", "").strip()
    rate = (
        ZipDeliveryRate.objects.select_related(
            "delivery_price_group", "site_prep_price_group"
        )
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
                "field": field,
                "label": DELIVERY_RATE_METADATA.get(field, {}).get("label", label),
                "tooltip": DELIVERY_RATE_METADATA.get(field, {}).get("tooltip", ""),
                "value": rate.delivery_price(field),
                "has_value": rate.delivery_price(field) is not None,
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
                is_override=True,
            ).select_related("site_prep_type")
        }
        zone_surcharges = {
            item.site_prep_type_id: item
            for item in DeliveryGroupSitePrepSurcharge.objects.filter(
                delivery_price_group=rate.site_prep_price_group,
                site_prep_type__active=True,
            )
        }
        for prep_type in SitePrepType.objects.filter(active=True).order_by("name"):
            zip_override = surcharges.get(prep_type.pk)
            zone_surcharge = zone_surcharges.get(prep_type.pk)
            surcharge = (
                zip_override.surcharge
                if zip_override
                else zone_surcharge.surcharge if zone_surcharge else Decimal("0.00")
            )
            prep_rows.append(
                {
                    "prep_type": prep_type,
                    "surcharge": surcharge,
                    "surcharge_is_set": zip_override is not None or zone_surcharge is not None,
                    "surcharge_source": "ZIP override" if zip_override else "ZIP zone",
                    "pricing": calculate_site_prep_price(
                        prep_type,
                        selected_width,
                        selected_length,
                        surcharge,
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


def site_prep_pricing_management(request):
    """Edit site-prep zone defaults and optional ZIP-specific overrides."""
    if not request.user.is_authenticated:
        return redirect_to_login(
            request.get_full_path(), redirect_field_name=REDIRECT_FIELD_NAME
        )
    if not (is_admin(request.user) or is_management(request.user)):
        raise PermissionDenied

    prep_types = SitePrepType.objects.filter(active=True).order_by("name")
    groups = DeliveryPriceGroup.objects.order_by("name")
    selected_type_id = (
        request.POST.get("site_prep_type")
        if request.method == "POST"
        else request.GET.get("site_prep_type")
    )
    selected_type = (
        prep_types.filter(pk=selected_type_id).first()
        if selected_type_id and selected_type_id.isdecimal()
        else prep_types.first()
    )
    selected_zone_id = (
        request.POST.get("zone_filter")
        if request.method == "POST"
        else request.GET.get("zone")
    )
    selected_zone = (
        groups.filter(pk=selected_zone_id).first()
        if selected_zone_id and selected_zone_id.isdecimal()
        else groups.first()
    )

    if request.method == "POST" and selected_type:
        zone_errors = []
        zone_values = {}
        for group in groups:
            raw = request.POST.get(f"group_surcharge_{group.pk}", "").strip()
            try:
                value = Decimal(raw or "0.00")
                if not value.is_finite():
                    raise InvalidOperation
                zone_values[group.pk] = value
            except InvalidOperation:
                zone_errors.append(f"Enter a valid amount for zone {group.name}.")

        zip_rows = (
            list(
                ZipDeliveryRate.objects.filter(site_prep_price_group=selected_zone)
                .order_by("zip_code")
            )
            if selected_zone
            else []
        )
        zip_values = []
        for rate in zip_rows:
            mode = request.POST.get(f"zip_mode_{rate.pk}", "zone")
            zone_id = request.POST.get(f"zip_zone_{rate.pk}", "")
            assigned_zone = (
                groups.filter(pk=zone_id).first() if zone_id.isdecimal() else None
            )
            if assigned_zone is None:
                zone_errors.append(f"Choose a valid zone for ZIP {rate.zip_code}.")
            surcharge = None
            if mode == "zip":
                raw = request.POST.get(f"zip_surcharge_{rate.pk}", "").strip()
                try:
                    surcharge = Decimal(raw)
                    if not surcharge.is_finite():
                        raise InvalidOperation
                except (InvalidOperation, TypeError):
                    zone_errors.append(
                        f"Enter a valid ZIP override for {rate.zip_code}."
                    )
            elif mode != "zone":
                zone_errors.append(f"Choose one pricing method for ZIP {rate.zip_code}.")
            zip_values.append((rate, assigned_zone, mode, surcharge))

        if zone_errors:
            for error in zone_errors[:10]:
                messages.error(request, error)
        else:
            with transaction.atomic():
                for group in groups:
                    DeliveryGroupSitePrepSurcharge.objects.update_or_create(
                        delivery_price_group=group,
                        site_prep_type=selected_type,
                        defaults={"surcharge": zone_values[group.pk]},
                    )
                for rate, assigned_zone, mode, surcharge in zip_values:
                    if rate.site_prep_price_group_id != assigned_zone.pk:
                        rate.site_prep_price_group = assigned_zone
                        rate.save(update_fields=["site_prep_price_group"])
                    override = ZipSitePrepSurcharge.objects.filter(
                        zip_delivery_rate=rate,
                        site_prep_type=selected_type,
                    )
                    if mode == "zip":
                        override.update_or_create(
                            zip_delivery_rate=rate,
                            site_prep_type=selected_type,
                            defaults={"surcharge": surcharge, "is_override": True}
                        )
                    else:
                        override.update(is_override=False)
            messages.success(request, "Site-prep surcharge settings saved.")
            return redirect(
                f"{request.path}?site_prep_type={selected_type.pk}"
                f"&zone={selected_zone.pk if selected_zone else ''}"
            )

    zone_prices = (
        {
            row.delivery_price_group_id: row.surcharge
            for row in DeliveryGroupSitePrepSurcharge.objects.filter(
                site_prep_type=selected_type
            )
        }
        if selected_type
        else {}
    )
    zone_rows = [
        {"group": group, "surcharge": zone_prices.get(group.pk, Decimal("0.00"))}
        for group in groups
    ]
    zip_rows = []
    if selected_type and selected_zone:
        surcharge_records = {
            row.zip_delivery_rate_id: row
            for row in ZipSitePrepSurcharge.objects.filter(
                zip_delivery_rate__site_prep_price_group=selected_zone,
                site_prep_type=selected_type,
            )
        }
        rates = (
            ZipDeliveryRate.objects.filter(site_prep_price_group=selected_zone)
            .select_related("site_prep_price_group")
            .order_by("zip_code")
        )
        for rate in rates:
            surcharge_record = surcharge_records.get(rate.pk)
            zip_rows.append(
                {
                    "rate": rate,
                    "surcharge_record": surcharge_record,
                    "mode": (
                        "zip"
                        if surcharge_record and surcharge_record.is_override
                        else "zone"
                    ),
                }
            )

    return render(
        request,
        "management/site_prep_pricing.html",
        {
            "title": "Site Prep ZIP Pricing",
            "prep_types": prep_types,
            "selected_type": selected_type,
            "groups": groups,
            "zone_rows": zone_rows,
            "selected_zone": selected_zone,
            "zip_rows": zip_rows,
        },
    )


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
                "value": rate.delivery_price(field),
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

