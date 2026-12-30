from calendar import monthrange
from decimal import Decimal

from delivery.constraints import (
    CLAMP_LENGTH_INCHES,
    MARGIN_BETWEEN_SHEDS_INCHES,
    NED_EAVES_INCHES,
    SIGNATURE_EAVES_INCHES,
)
from delivery.forms import (
    TrailerProfileForm,
    TruckLoadCreateForm,
    TruckLoadDatesForm,
    TruckLoadDriverForm,
)
from delivery.models import ClampDecision, LoadRule, LogisticsLane
from delivery.services.clamp_decisions import add_clamp_state, record_decision
from delivery.services.load_lifecycle import validate_assignment
from delivery.services.load_ordering import (
    mark_load_ordered as mark_load_ordered_service,
)
from delivery.services.load_recommendations import generate_load_recommendations
from delivery.services.load_summary import load_footprint
from delivery.services.load_visualization import build_load_visualization, deck_lengths
from delivery.services.logistics_graph import (
    available_logistics_stores,
    build_logistics_graph,
)
from delivery.services.logistics_lanes import (
    advance_load_lane,
    valid_next_lanes_for_load,
)
from delivery.services.shed_heights import get_height_settings
from delivery.validators import LoadValidator
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max, Prefetch, Q
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)
from inventory.calendar_utils import (
    assign_load_calendar_dates,
    build_google_calendar_event_link,
    build_shed_calendar_details,
)
from inventory.models import (
    ExtraLoadItem,
    POShippingShedLink,
    ShadeStructure,
    Shed,
    ShedHeightProfile,
    ShedShipmentPart,
    TrailerProfile,
    TruckLoad,
)
from inventory.services.extra_items import apply_action
from inventory.views import _get_checklist_payload
from stores.decorators import management_required
from stores.helpers import is_admin, is_management

from greenacres.responses import form_errors, save_response

# Constants
TOP_DECK_LENGTH = Decimal(10)
TOP_DECK_OVERHANG_MAX = Decimal(
    16
)  # Max total length allowed on top deck (with overhang)
LOWER_DECK_LENGTH = Decimal(43)
TRAILER_LENGTH = TOP_DECK_LENGTH + LOWER_DECK_LENGTH  # 53 ft total
LOAD_PALETTE_COUNT = 8
LOAD_PLANNING_HISTORY_MONTHS = 6
LOAD_PLANNING_SCOPES = {"active", "all", "no_date", "scheduled", "received"}
LOAD_CALENDAR_PALETTE = [
    {"dark": "#14532d", "light": "#dcfce7", "border": "#86efac", "text": "#052e16"},
    {"dark": "#1e3a8a", "light": "#dbeafe", "border": "#93c5fd", "text": "#172554"},
    {"dark": "#7c2d12", "light": "#ffedd5", "border": "#fdba74", "text": "#431407"},
    {"dark": "#581c87", "light": "#f3e8ff", "border": "#d8b4fe", "text": "#3b0764"},
    {"dark": "#0f766e", "light": "#ccfbf1", "border": "#5eead4", "text": "#042f2e"},
    {"dark": "#991b1b", "light": "#fee2e2", "border": "#fca5a5", "text": "#450a0a"},
    {"dark": "#374151", "light": "#f3f4f6", "border": "#d1d5db", "text": "#111827"},
    {"dark": "#854d0e", "light": "#fef3c7", "border": "#fcd34d", "text": "#422006"},
]


def _subtract_months(d, months):
    month_index = d.month - months - 1
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, monthrange(year, month)[1])
    return d.replace(year=year, month=month, day=day)


def _safe_return_url(request):
    referer = request.META.get("HTTP_REFERER", "")
    if url_has_allowed_host_and_scheme(
        referer,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return referer
    return reverse("load_index")


def load_planning_history_start():
    return _subtract_months(timezone.localdate(), LOAD_PLANNING_HISTORY_MONTHS)


def load_planning_window_filter():
    history_start = load_planning_history_start()
    return Q(pickup_date__isnull=True) | Q(pickup_date__gte=history_start)


def load_planning_scope_filter(scope):
    if scope == "active":
        return Q(received_date__isnull=True)
    if scope == "no_date":
        return Q(pickup_date__isnull=True)
    if scope == "scheduled":
        return Q(pickup_date__isnull=False, received_date__isnull=True)
    if scope == "received":
        return Q(pickup_date__isnull=False, received_date__isnull=False)
    return Q()


def normalize_load_planning_scope(scope, default="active"):
    scope = (scope or default).lower()
    return scope if scope in LOAD_PLANNING_SCOPES else default


def index(request):
    context = {}
    return render(request, "delivery/index.html", context=context)


@login_required
def make_load(request):
    if request.method == "POST":
        form = TruckLoadCreateForm(request.POST)
        if form.is_valid():
            load = form.save()
            return redirect("review_load", load_id=load.id)
    else:
        current_year = timezone.now().year
        result = TruckLoad.objects.filter(year=current_year).aggregate(
            Max("load_number")
        )
        next_number = (result["load_number__max"] or 0) + 1
        form = TruckLoadCreateForm(
            initial={"year": current_year, "load_number": next_number}
        )

    return render(
        request,
        "delivery/make_load.html",
        {"form": form, "title": "Create New Load"},
    )


@login_required
def next_load_number(request):
    """Return the next sequential load number for a given year as JSON."""
    try:
        year = int(request.GET.get("year") or timezone.now().year)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid year"}, status=400)
    result = TruckLoad.objects.filter(year=year).aggregate(Max("load_number"))
    next_number = (result["load_number__max"] or 0) + 1
    return JsonResponse({"next_number": next_number})


def get_item_effective_length(item):
    """Calculate effective length for any shippable item."""
    if isinstance(item, Shed):
        # Use kit dimensions if available, otherwise use shed dimensions
        if item.is_kit and item.kit_length:
            return Decimal(item.kit_length)
        return Decimal(item.length)
    elif isinstance(item, ShadeStructure):
        # Use kit dimensions if available, otherwise use structure dimensions
        if item.kit and item.kit_length:
            length = Decimal(item.kit_length)
        else:
            length = Decimal(item.length)
        return length
    elif isinstance(item, (ExtraLoadItem, ShedShipmentPart)):
        if not item.length:
            return Decimal(0)
        return Decimal(item.length)
    return Decimal(0)


def get_item_display_length(item):
    """Get display length for an item (for template display)."""
    if isinstance(item, Shed):
        # Show kit dimensions if available
        if item.is_kit and item.kit_length:
            return f"{item.kit_length} (kit)"
        return item.length
    elif isinstance(item, ShadeStructure):
        # Show kit dimensions if available
        if item.kit and item.kit_length:
            return f"{item.kit_length} (kit)"
        return item.length
    elif isinstance(item, (ExtraLoadItem, ShedShipmentPart)):
        return item.length or "Unknown"
    return "N/A"


def get_item_serial(item):
    """Get display identifier for an item."""
    return getattr(item, "serial", None) or getattr(item, "name", "N/A")


def can_manage_load(user):
    return user.is_authenticated and (
        user.is_staff
        or is_management(user)
        or is_admin(user)
        or user.has_perm("inventory.change_truckload")
    )


def _ordered_deck_sheds(sheds, deck, configs):
    """Keep saved positions for current members and append new sheds by ID."""
    saved = configs.get("_shed_order", {}).get(deck, [])
    ranks = {pk: index for index, pk in enumerate(saved)}
    return sorted(sheds, key=lambda shed: (ranks.get(shed.pk, len(saved)), shed.pk))


def _build_review_plan(load, *, persist_assignments=False):
    """Use the same placement and geometry for review and read-only PDF export."""
    load_item_configs = load.item_configs or {}
    lengths = deck_lengths(load_item_configs)
    top_length, lower_length = lengths["top"], lengths["lower"]
    # Exclude items that are contained within other sheds from the main lists
    assigned_sheds = Shed.objects.filter(
        load=load, contained_in_shed__isnull=True
    ).prefetch_related(
        "contained_items",
        "contained_shade_structures",
        "options",
        "option_links__option",
    )
    assigned_shade_structures = ShadeStructure.objects.filter(
        load=load, contained_in_shed__isnull=True
    )
    assigned_extra_items = ExtraLoadItem.objects.filter(load=load).prefetch_related(
        "contained_in_sheds"
    )
    assigned_shed_parts = ShedShipmentPart.objects.filter(load=load).prefetch_related(
        "contained_in_sheds", "shed"
    )

    top_deck = []
    lower_deck = []
    undecided = []

    top_used = Decimal(0)
    lower_used = Decimal(0)

    # Track sheds that need deck assignment updates (for bulk update to avoid N+1)
    sheds_to_update = []

    # Process assigned sheds
    for shed in assigned_sheds:
        effective_length = get_item_effective_length(shed)

        if shed.planner_assigned_deck == "top":
            top_deck.append(shed)
            top_used += effective_length
        elif shed.planner_assigned_deck == "lower":
            lower_deck.append(shed)
            lower_used += effective_length
        else:
            # Auto assign to deck if not manually assigned
            if effective_length + top_used <= top_length:
                shed.planner_assigned_deck = "top"
                top_deck.append(shed)
                top_used += effective_length
                sheds_to_update.append(shed)
            elif effective_length + lower_used <= lower_length:
                shed.planner_assigned_deck = "lower"
                lower_deck.append(shed)
                lower_used += effective_length
                sheds_to_update.append(shed)
            else:
                undecided.append(shed)

    # Bulk update all sheds that were auto-assigned
    if persist_assignments and sheds_to_update:
        Shed.objects.bulk_update(sheds_to_update, ["planner_assigned_deck"])

    # Order only the standalone sheds. Other cargo is appended by the planner below.
    shed_positions = {}
    for deck, sheds in (("top", top_deck), ("lower", lower_deck)):
        sheds[:] = _ordered_deck_sheds(sheds, deck, load_item_configs)
        shed_positions[deck] = []
        for index, shed in enumerate(sheds):
            config = load_item_configs.get(f"shed_{shed.pk}", {})
            shed.planner_position = {
                "number": index + 1,
                "forward": sheds[index - 1].pk if index else None,
                "aft": sheds[index + 1].pk if index + 1 < len(sheds) else None,
                "clamps": config.get("clamps_required"),
            }
            shed_positions[deck].append(shed)

    # Process assigned shade structures (they don't have planner_assigned_deck, so auto-assign)
    for structure in assigned_shade_structures:
        effective_length = get_item_effective_length(structure)
        # Auto-assign based on available space
        if effective_length + top_used <= top_length:
            top_deck.append(structure)
            top_used += effective_length
        elif effective_length + lower_used <= lower_length:
            lower_deck.append(structure)
            lower_used += effective_length
        else:
            undecided.append(structure)

    # Process assigned extra/partial cargo
    for extra_item in assigned_extra_items:
        if extra_item.on_deck:
            effective_length = get_item_effective_length(extra_item)
            if effective_length + top_used <= top_length:
                top_deck.append(extra_item)
                top_used += effective_length
            elif effective_length + lower_used <= lower_length:
                lower_deck.append(extra_item)
                lower_used += effective_length
            else:
                undecided.append(extra_item)

    for shed_part in assigned_shed_parts:
        if shed_part.on_deck:
            effective_length = get_item_effective_length(shed_part)
            if effective_length + top_used <= top_length:
                top_deck.append(shed_part)
                top_used += effective_length
            elif effective_length + lower_used <= lower_length:
                lower_deck.append(shed_part)
                lower_used += effective_length
            else:
                undecided.append(shed_part)

    visualization_defaults = {
        "margin_between_sheds_inches": MARGIN_BETWEEN_SHEDS_INCHES,
        "ned_eaves_per_side_inches": NED_EAVES_INCHES,
        "signature_eaves_per_side_inches": SIGNATURE_EAVES_INCHES,
        "clamp_length_inches": CLAMP_LENGTH_INCHES,
    }
    visualization_defaults.update(load_item_configs.get("_defaults", {}))
    height_settings = get_height_settings()
    load_visualization = build_load_visualization(
        top_deck,
        lower_deck,
        undecided,
        item_configs=load_item_configs,
        height_settings=height_settings,
    )
    add_clamp_state(
        load, load_visualization, [s for deck in shed_positions.values() for s in deck]
    )
    return (
        top_deck,
        lower_deck,
        undecided,
        shed_positions,
        visualization_defaults,
        height_settings,
        load_visualization,
    )


def review_load(request, load_id):
    load = get_object_or_404(
        TruckLoad.objects.select_related("current_lane", "driver"), id=load_id
    )
    load_item_configs = load.item_configs or {}
    profile = load_item_configs.get("_trailer")
    lengths = deck_lengths(load_item_configs)
    top_length, lower_length = lengths["top"], lengths["lower"]
    trailer_length = top_length + lower_length
    dates_form = TruckLoadDatesForm(instance=load)
    driver_form = (
        TruckLoadDriverForm(load=load) if can_manage_load(request.user) else None
    )
    next_logistics_lanes = (
        valid_next_lanes_for_load(load)
        if is_management(request.user) and not load.received_date
        else []
    )

    (
        top_deck,
        lower_deck,
        undecided,
        shed_positions,
        visualization_defaults,
        height_settings,
        load_visualization,
    ) = _build_review_plan(load, persist_assignments=True)
    # Build validation warnings after deck auto-assignment so alerts match the
    # load layout shown on the page.
    validator = LoadValidator()
    results = validator.validate_load(load)
    validation_warnings = [
        {
            "level": "warning" if r.severity == "warning" else "danger",
            "message": r.message,
        }
        for r in results
    ]

    unassigned_sheds = (
        Shed.objects.filter(
            status__in=[Shed.Status.TO_ORDER, Shed.Status.ORDERED],
            load__isnull=True,
            contained_in_shed__isnull=True,
        )
        .exclude(po_shipping_link__received_quantity__gt=0)
        .prefetch_related("options", "option_links__option")
    )
    # Note: ShadeStructure doesn't have a status field, so we just check for no load
    unassigned_shade_structures = ShadeStructure.objects.filter(
        load__isnull=True, contained_in_shed__isnull=True
    )
    outstanding = (
        ExtraLoadItem.objects.outstanding()
        .select_related("load", "manufacturer")
        .order_by("name")
    )
    unassigned_extra_items = outstanding.filter(load__isnull=True)
    unassigned_shed_parts = ShedShipmentPart.objects.filter(load__isnull=True)
    planned_loads = open_loads()

    # Match the rendered allocation. Top overflow also occupies the first part
    # of the lower deck, so count that shared space only once in the total.
    top, lower = load_visualization["decks"]
    top_used = Decimal(str(round(top["used"], 8)))
    lower_used = Decimal(str(round(lower["used"], 8)))
    top_overflow = max(Decimal(0), top_used - top_length)
    effective_lower_used = max(top_overflow, lower_used)
    total_used = min(top_used, top_length) + effective_lower_used
    top_remaining = top_length - top_used
    lower_remaining = lower_length - effective_lower_used
    total_remaining = trailer_length - total_used
    top_capacity_percent = min(top_used / top_length * 100, Decimal(100))
    lower_capacity_percent = min(
        effective_lower_used / lower_length * 100, Decimal(100)
    )
    total_capacity_percent = min(total_used / trailer_length * 100, Decimal(100))
    top_overhang_warning = top_remaining < 0
    top_overhang_critical = top_used > (
        top_length if profile else TOP_DECK_OVERHANG_MAX
    )
    lower_over_capacity = lower_remaining < 0
    total_over_capacity = total_remaining < 0

    from delivery.services.load_planner import _decimal_inches_height_to_feet

    height_profile_rows = []
    for height_profile in ShedHeightProfile.objects.all():
        inches_total = int(
            (
                _decimal_inches_height_to_feet(height_profile.base_height_ft)
                * Decimal(12)
            ).quantize(Decimal("1"))
        )
        height_profile_rows.append(
            {
                "style": height_profile.get_style_display(),
                "style_value": height_profile.style,
                "width": height_profile.width,
                "height_feet": inches_total // 12,
                "height_inches": inches_total % 12,
            }
        )
    height_threshold_fields = [
        {"key": key, "label": label, "value": height_settings[key]}
        for key, label in (
            ("caution_threshold_inches", "Caution threshold"),
            ("warning_threshold_inches", "Warning threshold"),
            ("danger_threshold_inches", "Danger threshold"),
        )
    ]
    height_modifier_fields = [
        {"key": key, "label": label, "value": height_settings[key]}
        for key, label in (
            ("ridge_vent_add_inches", "Ridge vent adjustment"),
            ("cupola_add_inches", "Cupola adjustment"),
            ("wall_raise_default_inches", "Unspecified wall raise"),
            ("metal_roof_add_inches", "Metal roof adjustment"),
            ("top_deck_height_inches", "Top deck height from ground"),
            ("lower_deck_height_inches", "Lower deck height from ground"),
        )
    ]
    height_message_fields = [
        {"key": key, "label": label, "value": height_settings[key]}
        for key, label in (
            ("caution_message", "Caution"),
            ("warning_message", "Warning"),
            ("danger_message", "Danger"),
        )
    ]

    manager = is_management(request.user)
    profiles = list(TrailerProfile.objects.all()) if manager else []
    current_profile = next((p for p in profiles if p.snapshot() == profile), None)
    context = {
        "trailer_profile": profile,
        "trailer_profiles": profiles,
        "current_profile": current_profile,
        "top_length": top_length,
        "lower_length": lower_length,
        "trailer_length": trailer_length,
        "load": load,
        "dates_form": dates_form,
        "can_send_load_email": can_manage_load(request.user),
        "driver_form": driver_form,
        "top_deck": top_deck,
        "lower_deck": lower_deck,
        "undecided_sheds": undecided,
        "top_used": top_used,
        "lower_used": lower_used,
        "effective_lower_used": effective_lower_used,
        "top_remaining": top_remaining,
        "lower_remaining": lower_remaining,
        "top_capacity_percent": top_capacity_percent,
        "lower_capacity_percent": lower_capacity_percent,
        "top_overhang_warning": top_overhang_warning,
        "top_overhang_critical": top_overhang_critical,
        "lower_over_capacity": lower_over_capacity,
        "total_used": total_used,
        "total_remaining": total_remaining,
        "load_visualization": load_visualization,
        "visualization_defaults": visualization_defaults,
        "height_settings": height_settings,
        "height_profiles": height_profile_rows,
        "height_threshold_fields": height_threshold_fields,
        "height_modifier_fields": height_modifier_fields,
        "height_message_fields": height_message_fields,
        "shed_style_choices": Shed.Style.choices,
        "shed_width_choices": Shed.Width.choices,
        "is_management": manager,
        "total_capacity_percent": total_capacity_percent,
        "total_over_capacity": total_over_capacity,
        "planned_loads": planned_loads,
        "get_item_display_length": get_item_display_length,
        "get_item_serial": get_item_serial,
        "validation_warnings": validation_warnings,
        "next_logistics_lanes": next_logistics_lanes,
        "shed_positions": shed_positions,
    }
    # Reordering and allowances don't change the pool of unassigned candidates.
    # Avoid generating and saving a recommendation batch on every planner edit.
    if request.GET.get("panel") == "visualization":
        return render(request, "delivery/review_load.html#load_plan", context)

    recommendation_batch = generate_load_recommendations(load, user=request.user)
    recommendation_items = recommendation_batch.items.select_related("shed")
    recommended_sheds = recommendation_items.filter(recommended=True)
    recommendations_by_shed_id = {
        recommendation.shed_id: recommendation
        for recommendation in recommendation_items
    }
    unassigned_shed_rows = [
        {
            "shed": shed,
            "recommendation": recommendations_by_shed_id.get(shed.id),
        }
        for shed in unassigned_sheds
    ]
    suggested_sheds = Shed.objects.filter(
        id__in=recommended_sheds.values_list("shed_id", flat=True)
    )
    not_recommended_sheds = (
        recommendation_items.filter(recommended=False)
        if recommendation_batch.scoring_snapshot.get("show_rejected_candidates")
        else []
    )

    context.update(
        {
            "recommendation_batch": recommendation_batch,
            "recommended_sheds": recommended_sheds,
            "suggested_sheds": suggested_sheds,
            "not_recommended_sheds": not_recommended_sheds,
            "unassigned_sheds": unassigned_sheds,
            "unassigned_shed_rows": unassigned_shed_rows,
            "unassigned_shade_structures": unassigned_shade_structures,
            "unassigned_extra_items": unassigned_extra_items,
            "other_extras": outstanding.exclude(load__isnull=True).exclude(load=load),
            "packed_extras": outstanding.filter(
                load=load, contained_in_sheds__isnull=False
            )
            .distinct()
            .prefetch_related("contained_in_sheds"),
            "extra_history": extra_history(load),
            "unassigned_shed_parts": unassigned_shed_parts,
        }
    )
    return render(request, "delivery/review_load.html", context)


@management_required
@require_POST
def update_shed_height_override(request, shed_id):
    shed = get_object_or_404(Shed, id=shed_id)
    feet = (request.POST.get("height_feet") or "").strip()
    inches = (request.POST.get("height_inches") or "").strip()
    if not feet and not inches:
        shed.overall_height_override_inches = None
        shed.height_override_note = ""
    else:
        try:
            feet_value = int(feet)
            inches_value = int(inches or "0")
        except (TypeError, ValueError):
            return save_response(
                request,
                _safe_return_url(request),
                "Enter a valid height in feet and inches.",
                error=True,
            )
        total_inches = feet_value * 12 + inches_value
        if feet_value < 0 or not 0 <= inches_value < 12 or not 1 <= total_inches <= 360:
            return save_response(
                request,
                _safe_return_url(request),
                "Overall height must be between 1 inch and 30 feet.",
                error=True,
            )
        shed.overall_height_override_inches = total_inches
        shed.height_override_note = (
            request.POST.get("height_override_note") or ""
        ).strip()[:240]
    shed.save(update_fields=["overall_height_override_inches", "height_override_note"])
    return save_response(
        request,
        _safe_return_url(request),
        f"Overall height updated for shed {shed.serial}.",
    )


@management_required
@require_POST
def update_shed_height_profile(request):
    return_to = _safe_return_url(request)
    style = request.POST.get("style", "")
    width = request.POST.get("width", "") or None
    try:
        feet = int(request.POST.get("height_feet", ""))
        inches = int(request.POST.get("height_inches", ""))
    except (TypeError, ValueError):
        return save_response(
            request,
            return_to,
            "Enter a valid default height in feet and inches.",
            error=True,
        )
    if style not in dict(Shed.Style.choices) or (
        width and width not in dict(Shed.Width.choices)
    ):
        return save_response(
            request, return_to, "Choose a valid shed style and width.", error=True
        )
    if feet < 0 or not 0 <= inches < 12 or not 1 <= feet * 12 + inches <= 360:
        return save_response(
            request,
            return_to,
            "Default height must be between 1 inch and 30 feet.",
            error=True,
        )
    encoded_height = Decimal(f"{feet}.{inches:02d}")
    ShedHeightProfile.objects.update_or_create(
        style=style,
        width=width,
        defaults={"base_height_ft": encoded_height},
    )
    message = "Shed height default saved."
    if width is None:
        own = ShedHeightProfile.objects.filter(style=style).exclude(width=None)
        widths = sorted(own.values_list("width", flat=True), key=int)
        if widths:
            message += (
                f" Widths {', '.join(widths)} have their own heights, "
                "so this does not change them."
            )
    return save_response(request, return_to, message)


@management_required
@require_POST
def update_height_alert_settings(request):
    return_to = _safe_return_url(request)
    settings = get_height_settings()
    integer_fields = (
        "caution_threshold_inches",
        "warning_threshold_inches",
        "danger_threshold_inches",
        "ridge_vent_add_inches",
        "cupola_add_inches",
        "wall_raise_default_inches",
        "metal_roof_add_inches",
        "top_deck_height_inches",
        "lower_deck_height_inches",
    )
    for name in integer_fields:
        try:
            value = int(request.POST.get(name, ""))
        except (TypeError, ValueError):
            return save_response(
                request,
                return_to,
                "Height thresholds and adjustments must be whole inches.",
                error=True,
            )
        if not 0 <= value <= 360:
            return save_response(
                request,
                return_to,
                "Height thresholds and adjustments must be 0-360 inches.",
                error=True,
            )
        settings[name] = value
    if not (
        settings["caution_threshold_inches"]
        < settings["warning_threshold_inches"]
        < settings["danger_threshold_inches"]
    ):
        return save_response(
            request,
            return_to,
            "Caution must be below Warning, and Warning below Danger.",
            error=True,
        )
    for name in ("caution_message", "warning_message", "danger_message"):
        message = (request.POST.get(name) or "").strip()
        if not message:
            return save_response(
                request, return_to, "Each height alert needs a message.", error=True
            )
        settings[name] = message[:240]
    rule, _ = LoadRule.objects.get_or_create(
        slug="shed-height-limit",
        defaults={
            "name": "Shed height limit",
            "rule_type": LoadRule.RuleType.HEIGHT_CONSTRAINT,
            "severity": LoadRule.Severity.HARD_FAIL,
            "config": {"max_height": "14.0"},
        },
    )
    rule.config = {**(rule.config or {}), **settings}
    rule.save(update_fields=["config", "updated_at"])
    return save_response(
        request, return_to, "Height alert thresholds and adjustments saved."
    )


@management_required
@require_POST
@transaction.atomic
def set_load_trailer(request, load_id):
    """Changing a saved profile never resizes another load's existing plan."""
    load = get_object_or_404(TruckLoad.objects.select_for_update(), pk=load_id)
    configs = dict(load.item_configs or {})
    action = request.POST.get("action")
    profile_id = request.POST.get("profile_id", "")
    if profile_id and (not profile_id.isdecimal() or len(profile_id) > 18):
        return JsonResponse({"message": "Invalid trailer."}, status=400)
    profile = None
    if profile_id:
        profile = (
            TrailerProfile.objects.select_for_update().filter(pk=profile_id).first()
        )
        if not profile:
            return JsonResponse(
                {"message": "This trailer is no longer available."}, status=404
            )
    if action == "save":
        form = TrailerProfileForm(request.POST, instance=profile)
        if not form.is_valid():
            message = next(iter(form.errors.values()))[0]
            return JsonResponse({"message": message}, status=400)
        profile = form.save()
        profile.refresh_from_db()
    elif action != "select" or "profile_id" not in request.POST:
        return JsonResponse({"message": "Choose a trailer."}, status=400)

    if profile is None:
        configs.pop("_trailer", None)
    else:
        configs["_trailer"] = profile.snapshot()
    TruckLoad.objects.filter(pk=load.pk).update(item_configs=configs)
    return JsonResponse({"trailer": configs.get("_trailer")})


@management_required
@require_POST
@transaction.atomic
def move_load_shed(request, load_id, shed_id):
    """Swap only the adjacent pair the planner saw when clicking the button."""
    deck = request.POST.get("deck")
    step = {"forward": -1, "aft": 1}.get(request.POST.get("direction"))
    if deck not in ("top", "lower") or step is None:
        return HttpResponseBadRequest("Invalid deck or direction.")

    load = get_object_or_404(TruckLoad.objects.select_for_update(), pk=load_id)
    sheds = (
        Shed.objects.select_for_update()
        .filter(load=load, planner_assigned_deck=deck, contained_in_shed__isnull=True)
        .only("pk")
    )
    configs = dict(load.item_configs or {})
    ids = [shed.pk for shed in _ordered_deck_sheds(sheds, deck, configs)]
    if shed_id not in ids:
        return HttpResponse("Shed is no longer on this deck.", status=409)
    index = ids.index(shed_id)
    target = index + step
    if not 0 <= target < len(ids) or str(ids[target]) != request.POST.get("neighbor"):
        return HttpResponse("Deck order changed. Refresh before moving.", status=409)

    ids[index], ids[target] = ids[target], ids[index]
    configs.setdefault("_shed_order", {})[deck] = ids
    TruckLoad.objects.filter(pk=load.pk).update(item_configs=configs)
    return JsonResponse({"deck": deck, "shed_ids": ids})


@management_required
@require_POST
@transaction.atomic
def update_load_visualization_defaults(request, load_id):
    load = get_object_or_404(TruckLoad.objects.select_for_update(), pk=load_id)
    return_to = reverse("review_load", args=[load_id])
    fields = (
        "margin_between_sheds_inches",
        "ned_eaves_per_side_inches",
        "signature_eaves_per_side_inches",
        "clamp_length_inches",
    )
    defaults = {}
    for name in fields:
        if name.startswith("signature") and not request.POST.get(name, "").strip():
            continue  # use the standard figure
        try:
            value = int(request.POST.get(name, ""))
        except (TypeError, ValueError):
            return save_response(
                request,
                return_to,
                f"{name.replace('_', ' ').title()} must be 0-120 inches.",
                error=True,
            )
        if not 0 <= value <= 120:
            return save_response(
                request,
                return_to,
                f"{name.replace('_', ' ').title()} must be 0-120 inches.",
                error=True,
            )
        defaults[name] = value
    configs = dict(load.item_configs or {})
    configs["_defaults"] = defaults
    TruckLoad.objects.filter(pk=load.pk).update(item_configs=configs)
    return save_response(
        request, return_to, "Load visualization length defaults updated."
    )


@management_required
@require_POST
@transaction.atomic
def toggle_item_clamps(request, load_id, shed_id):
    load = get_object_or_404(TruckLoad.objects.select_for_update(), pk=load_id)
    shed = get_object_or_404(Shed, id=shed_id, load=load)
    configs = dict(load.item_configs or {})
    config = dict(configs.get(f"shed_{shed.pk}", {}))
    choice = request.POST.get("clamps")
    suggestion = request.POST.get("suggestion", "")
    if suggestion and suggestion not in ClampDecision.Suggestion.values:
        return HttpResponseBadRequest("Invalid clamp suggestion.")
    *_, plan = _build_review_plan(load)
    conditions = next(
        (
            box["clamp_conditions"]
            for deck in plan["decks"]
            for box in deck["boxes"]
            if box["kind"] == "shed" and box["id"] == shed.pk
        ),
        "",
    )
    # The planner must be choosing for the load as it is now.
    if request.POST.get("conditions", conditions) != conditions:
        return HttpResponse("The load changed. Refresh before choosing.", status=409)
    if (
        choice == "no"
        and suggestion == ClampDecision.Suggestion.REQUIRED
        and not request.POST.get("note", "").strip()
    ):
        return JsonResponse(
            {"message": "Add a reason for not using clamps on this shed."}, status=400
        )
    if choice is None:  # Existing callers toggle the saved value.
        config["clamps_required"] = not bool(config.get("clamps_required"))
    elif choice in ("yes", "no"):
        config["clamps_required"] = choice == "yes"
    elif choice == "unset":
        config.pop("clamps_required", None)
    else:
        return HttpResponseBadRequest("Invalid clamp choice.")
    configs[f"shed_{shed.pk}"] = config
    TruckLoad.objects.filter(pk=load.pk).update(item_configs=configs)
    saved = {True: "yes", False: "no", None: "unset"}[config.get("clamps_required")]
    record_decision(load, shed, saved, request.user, request.POST, conditions)
    return JsonResponse({"clamps_required": config.get("clamps_required")})


@require_POST
def reassign_shed(request, shed_id, deck):
    """Handle reassignment of sheds or shade structures to different decks."""
    # Shed and ShadeStructure use independent, overlapping primary keys.
    kind = request.POST.get("kind")
    if kind not in (None, "shed", "shade"):
        return HttpResponseBadRequest("Invalid item type")
    shed = None
    shade_structure = None
    if kind != "shade":
        shed = Shed.objects.filter(pk=shed_id).first()
    if not shed and kind != "shed":
        shade_structure = ShadeStructure.objects.filter(pk=shed_id).first()
    if not shed and not shade_structure:
        return HttpResponseBadRequest("Item not found")

    if deck not in ["top", "lower", "unassigned"]:
        return HttpResponseBadRequest("Invalid deck")

    if deck == "unassigned":
        if shed:
            shed.planner_assigned_deck = None
            shed.load = None
            shed.save()
        elif shade_structure:
            shade_structure.load = None
            shade_structure.save()
    else:
        load_id = request.POST.get("load_id")

        if not load_id:
            referring_url = request.META.get("HTTP_REFERER", "")
            try:
                load_id = referring_url.strip("/").split("/")[-2]
            except Exception:
                load_id = None

        try:
            load = TruckLoad.objects.get(id=int(load_id))
            if shed:
                if POShippingShedLink.objects.filter(
                    shed=shed, received_quantity__gt=0
                ).exists():
                    return HttpResponseBadRequest(
                        "This shed has a received quantity on its PO and cannot be assigned to a load."
                    )
                shed.planner_assigned_deck = deck
                shed.load = load
                shed.pickup_date = load.pickup_date
                shed.save()
            elif shade_structure:
                shade_structure.load = load
                shade_structure.save()

            validate_assignment(load, request.user)
        except Exception:
            return HttpResponseBadRequest("Could not determine load")

    return HttpResponse("OK")


@login_required
@require_POST
@transaction.atomic
def update_load_driver(request, load_id):
    if not can_manage_load(request.user):
        raise PermissionDenied
    load = get_object_or_404(TruckLoad.objects.select_for_update(), id=load_id)
    form = TruckLoadDriverForm(request.POST, load=load, lock=True)
    if form.is_valid():
        # Tracking only: don't run date propagation, notifications or calendar hooks.
        TruckLoad.objects.filter(pk=load.pk).update(driver=form.cleaned_data["driver"])
    return save_response(
        request,
        reverse("review_load", args=[load_id]),
        form_errors(form) or "Load driver updated.",
        error=not form.is_valid(),
    )


@require_POST
def update_load_dates(request, load_id):
    load = get_object_or_404(TruckLoad, id=load_id)
    old_order_date = load.order_date
    old_ordered = load.ordered
    return_to = reverse("review_load", args=[load_id])
    form = TruckLoadDatesForm(request.POST, instance=load)
    if not form.is_valid():
        return save_response(request, return_to, form_errors(form), error=True)
    load = form.save(commit=False)
    if form.changed_data:
        load.save(update_fields=form.changed_data)
    if load.ordered and (not old_ordered or load.order_date != old_order_date):
        mark_load_ordered_service(load, ordered_date=load.order_date, user=request.user)
    # Ordering a load without a date fills in today, so report what was stored.
    values = {name: getattr(load, name) for name in form.fields}
    return save_response(request, return_to, "Load dates updated.", values=values)


@require_POST
def mark_load_ordered(request, load_id):
    load = get_object_or_404(TruckLoad, id=load_id)
    result = mark_load_ordered_service(load, user=request.user)
    messages.success(
        request,
        (
            f"Load marked ordered for {result.order_date:%b %d, %Y}. "
            f"{result.sheds_marked_ordered} sheds moved to Ordered; "
            f"{result.shade_structures_dated} shade structures dated. "
            "Extra Load Items were not changed."
        ),
    )
    return redirect("review_load", load_id=load_id)


@management_required
@require_POST
def advance_load_logistics_lane(request, load_id):
    load = get_object_or_404(
        TruckLoad.objects.select_related("current_lane"), id=load_id
    )
    lane = get_object_or_404(LogisticsLane, id=request.POST.get("lane_id"))
    try:
        advance_load_lane(load, lane)
    except ValidationError as error:
        messages.error(request, "; ".join(error.messages))
    else:
        messages.success(request, f"{load} is now confirmed on {lane.label}.")
    return redirect("review_load", load_id=load_id)


def _dashboard_delivery_dates():
    """Use the active dashboard's cohort, independent of the selected UI filter."""
    loads = TruckLoad.objects.filter(
        load_planning_window_filter(), received_date__isnull=True
    )
    return assign_load_calendar_dates(list(loads))


@login_required
@never_cache
@require_GET
def load_shed_models(request, load_id):
    """Shed designs for the real-shapes view. Reads only."""
    from delivery.services.load_pictures import load_drawing

    return JsonResponse(load_drawing(get_object_or_404(TruckLoad, pk=load_id)))


@login_required
@require_http_methods(["GET", "POST"])
def loading_guide_pdf(request, load_id):
    """The printable guide. Saves only its pictures, for the next Loading Brief.

    Only a browser can draw the sheds, so opening this address in one first shows a
    page that draws them and posts them back here. ``?schematic=1`` skips that.
    """
    from delivery.services.load_pictures import (
        BadPicture,
        StalePlan,
        accept_pictures,
        load_drawing,
    )
    from delivery.services.loading_guide import build_loading_guide
    from django.http import FileResponse

    load = get_object_or_404(TruckLoad, pk=load_id)
    if (
        request.method == "GET"
        and "schematic" not in request.GET
        and "text/html" in request.headers.get("Accept", "")
    ):
        response = render(request, "delivery/draw_loading_guide.html", {"load": load})
        patch_vary_headers(response, ["Accept"])
        return response
    *_, visualization = _build_review_plan(load)
    width, length = load_footprint(load)
    delivery = load.received_date or _dashboard_delivery_dates().get(load.pk)
    pictures = None
    if request.method == "POST":
        key = load_drawing(load, visualization)["key"]
        try:
            pictures = accept_pictures(
                load, request.POST, ("guide", "side", "top"), key=key
            )
        except StalePlan:
            messages.warning(
                request, "The load changed while its guide was drawn. Open it again."
            )
            return redirect("review_load", load_id=load.pk)
        except BadPicture:
            pass  # the guide still has its schematic drawing
        if pictures and can_manage_load(request.user):
            from delivery.services.loading_brief import save_pictures

            save_pictures(load, key, pictures)
    pdf = build_loading_guide(
        load, visualization, width, length, delivery, pictures=pictures
    )
    return FileResponse(
        pdf,
        filename=f"Load-{load.year}-{load.load_number}-Loading-Guide.pdf",
        content_type="application/pdf",
    )


@login_required()
def load_contents(request):
    """
    Show only loads with a pickup date.
    Default: scheduled (pickup set AND not received).
    Supports ?scope=all|scheduled|received and optional ?year=YYYY.
    """
    scope = (request.GET.get("scope") or "scheduled").lower()
    year_param = request.GET.get("year")

    qs = TruckLoad.objects.all()

    if year_param:
        try:
            qs = qs.filter(year=int(year_param))
        except (TypeError, ValueError):
            pass

    if scope == "received":
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=False)
    elif scope in ("open", "scheduled"):
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=True)
        scope = "scheduled"
    elif scope == "all":
        qs = qs.filter(pickup_date__isnull=False)
    else:
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=True)
        scope = "scheduled"

    # Order newest first; prefetch sheds and shade structures for template loop
    qs = qs.order_by("-year", "-load_number").prefetch_related(
        Prefetch(
            "shed_set",
            queryset=Shed.objects.prefetch_related("options", "contained_items"),
        ),
        "shade_structures",
        "extra_load_items__contained_in_sheds",
        "shed_shipment_parts__contained_in_sheds",
        "shed_shipment_parts__shed",
    )

    # ------------------------------------------------------------------ #
    # Pre-compute the Google Calendar date for each load.                 #
    #                                                                      #
    # Events are placed on the Monday *following* the load's pickup week. #
    # When multiple loads share the same pickup week, they are offset by   #
    # sequential load_number: 1st load → Monday, 2nd → Tuesday, etc.      #
    # ------------------------------------------------------------------ #
    # Evaluate the queryset once so we can iterate it twice.
    truck_loads = list(qs)

    assign_load_calendar_dates(truck_loads)

    def _count_incomplete_checklist_tasks(obj):
        payload = _get_checklist_payload(obj) or {}
        return sum(
            1 for item in payload.get("items", []) if not item.get("is_completed")
        )

    for load in truck_loads:
        widest_width, total_length = load_footprint(load)
        total_items = 0
        incomplete_checklist_tasks = 0

        # _calendar_date is set above for any load with a pickup_date.
        cal_date = getattr(load, "_calendar_date", None)

        # Process sheds
        for shed in load.shed_set.all():
            total_items += 1
            incomplete_checklist_tasks += _count_incomplete_checklist_tasks(shed)
            # Generate Google Calendar URLs for each shed (Elk and Marietta formats)
            shed_date = shed.pickup_date or load.pickup_date
            if shed_date:
                shed_details = build_shed_calendar_details(
                    shed,
                    load=load,
                    contained_in_serial=(
                        shed.contained_in_shed.serial
                        if shed.contained_in_shed_id
                        else None
                    ),
                )

                # Build Elk calendar title
                ned_str = "NED" if shed.NED else ""
                paint_str = "P" if shed.siding_painted else "V"
                kit_str = "~KIT" if shed.is_kit else ""
                pickup_str = (
                    shed.pickup_date.strftime("%m/%d/%Y") if shed.pickup_date else "TBD"
                )

                elk_title = (
                    f"{shed.serial}~{shed.width}x{shed.length}{ned_str}{paint_str}"
                    f"{shed.display_abbreviation()}{kit_str}~{shed.customer_code}~f/d {pickup_str}~JMM"
                )

                # Build Marietta calendar title
                marietta_title = (
                    f"Shed~{shed.customer_code}~{shed.width}x{shed.length}{ned_str}{paint_str}"
                    f"{shed.display_abbreviation()}{kit_str}~JMM"
                )

                try:
                    shed.elk_calendar_url = build_google_calendar_event_link(
                        title=elk_title,
                        start=cal_date,
                        end=cal_date,
                        details=shed_details,
                        location="",
                        all_day=True,
                    )
                    shed.marietta_calendar_url = build_google_calendar_event_link(
                        title=marietta_title,
                        start=cal_date,
                        end=cal_date,
                        details=shed_details,
                        location="",
                        all_day=True,
                    )
                except (ValueError, TypeError):
                    shed.elk_calendar_url = None
                    shed.marietta_calendar_url = None
            else:
                shed.elk_calendar_url = None
                shed.marietta_calendar_url = None

            # Exclude items that are physically contained in another shed
            # from load footprint calculations to avoid double-counting.
            if shed.contained_in_shed_id:
                continue
            for contained_shed in shed.contained_items.all():
                contained_shed_date = contained_shed.pickup_date or load.pickup_date
                if contained_shed_date:
                    contained_shed_details = build_shed_calendar_details(
                        contained_shed,
                        load=load,
                        contained_in_serial=shed.serial,
                    )

                    contained_ned_str = "NED" if contained_shed.NED else ""
                    contained_paint_str = "P" if contained_shed.siding_painted else "V"
                    contained_pickup_str = (
                        contained_shed.pickup_date.strftime("%m/%d/%Y")
                        if contained_shed.pickup_date
                        else "TBD"
                    )
                    contained_elk_title = (
                        f"{contained_shed.serial}~{contained_shed.width}x{contained_shed.length}"
                        f"{contained_ned_str}{contained_paint_str}"
                        f"{contained_shed.display_abbreviation()}~KIT~"
                        f"{contained_shed.customer_code or 'N/A'}~f/d {contained_pickup_str}~JMM"
                    )
                    contained_marietta_title = (
                        f"Shed~{contained_shed.customer_code or 'N/A'}~"
                        f"{contained_shed.width}x{contained_shed.length}"
                        f"{contained_ned_str}{contained_paint_str}"
                        f"{contained_shed.display_abbreviation()}~KIT~JMM"
                    )
                    try:
                        contained_shed.elk_calendar_url = (
                            build_google_calendar_event_link(
                                title=contained_elk_title,
                                start=cal_date,
                                end=cal_date,
                                details=contained_shed_details,
                                location="",
                                all_day=True,
                            )
                        )
                        contained_shed.marietta_calendar_url = (
                            build_google_calendar_event_link(
                                title=contained_marietta_title,
                                start=cal_date,
                                end=cal_date,
                                details=contained_shed_details,
                                location="",
                                all_day=True,
                            )
                        )
                    except (ValueError, TypeError):
                        contained_shed.elk_calendar_url = None
                        contained_shed.marietta_calendar_url = None
                else:
                    contained_shed.elk_calendar_url = None
                    contained_shed.marietta_calendar_url = None
                if contained_shed.load_id == load.id:
                    continue
                total_items += 1
                incomplete_checklist_tasks += _count_incomplete_checklist_tasks(
                    contained_shed
                )

        # Process shade structures
        for structure in load.shade_structures.all():
            total_items += 1
            incomplete_checklist_tasks += _count_incomplete_checklist_tasks(structure)
            # Generate Google Calendar URLs for shade structures
            structure_date = structure.order_date or load.pickup_date
            if structure_date:
                structure_details = (
                    f"Customer: {structure.customer_code}\n"
                    if structure.customer_code
                    else ""
                )
                structure_details += (
                    f"Type: {structure.get_structure_style_display()}\n"
                )
                structure_details += f"Shape: {structure.get_shape_display()}"

                # Build Elk calendar title for shade structure
                kit_str = "~KIT" if structure.kit else ""
                # Use kit dimensions if available for display
                display_width = (
                    structure.kit_width
                    if (structure.kit and structure.kit_width)
                    else structure.width
                )
                display_length = (
                    structure.kit_length
                    if (structure.kit and structure.kit_length)
                    else structure.length
                )
                pickup_str = (
                    structure.order_date.strftime("%m/%d/%Y")
                    if structure.order_date
                    else "TBD"
                )

                elk_title = (
                    f"{structure.serial}~{display_width}x{display_length}"
                    f"{kit_str}~{structure.customer_code or 'N/A'}~f/d {pickup_str}~JMM"
                )

                # Build Marietta calendar title for shade structure
                marietta_title = (
                    f"Shade~{structure.customer_code or 'N/A'}~{display_width}x{display_length}"
                    f"{kit_str}~JMM"
                )

                try:
                    structure.elk_calendar_url = build_google_calendar_event_link(
                        title=elk_title,
                        start=cal_date,
                        end=cal_date,
                        details=structure_details,
                        location="",
                        all_day=True,
                    )
                    structure.marietta_calendar_url = build_google_calendar_event_link(
                        title=marietta_title,
                        start=cal_date,
                        end=cal_date,
                        details=structure_details,
                        location="",
                        all_day=True,
                    )
                except (ValueError, TypeError):
                    structure.elk_calendar_url = None
                    structure.marietta_calendar_url = None
            else:
                structure.elk_calendar_url = None
                structure.marietta_calendar_url = None

        load.pending_extras = [
            item for item in load.extra_load_items.all() if item.outstanding
        ]
        for extra_item in load.extra_load_items.all():
            total_items += 1
            if extra_item.outstanding:
                incomplete_checklist_tasks += _count_incomplete_checklist_tasks(
                    extra_item
                )
            item_date = load.pickup_date
            if item_date:
                item_details = [f"Item: {extra_item.name}"]
                if load.notes:
                    item_details.append(f"Load Notes: {load.notes}")
                if extra_item.notes:
                    item_details.append(f"Item Notes: {extra_item.notes}")

                elk_title = (
                    f"{extra_item.serial or extra_item.name}"
                    f"~{extra_item.width}x{extra_item.length}~OTHER~{extra_item.name}"
                )
                marietta_title = (
                    f"Other~{extra_item.serial or extra_item.name}"
                    f"~{extra_item.width}x{extra_item.length}~{extra_item.name}~JMM"
                )

                try:
                    extra_item.elk_calendar_url = build_google_calendar_event_link(
                        title=elk_title,
                        start=cal_date,
                        end=cal_date,
                        details="\n".join(item_details),
                        location="",
                        all_day=True,
                    )
                    extra_item.marietta_calendar_url = build_google_calendar_event_link(
                        title=marietta_title,
                        start=cal_date,
                        end=cal_date,
                        details="\n".join(item_details),
                        location="",
                        all_day=True,
                    )
                except (TypeError, ValueError):
                    extra_item.elk_calendar_url = None
                    extra_item.marietta_calendar_url = None
            else:
                extra_item.elk_calendar_url = None
                extra_item.marietta_calendar_url = None

        for shed_part in load.shed_shipment_parts.all():
            total_items += 1
            incomplete_checklist_tasks += _count_incomplete_checklist_tasks(shed_part)
        if total_length:
            width_segment = f"{widest_width} wide " if widest_width else ""
            load.elk_calendar_header = f"Load: #{load.year}-{load.load_number} {width_segment}{total_length} ft"
        else:
            load.elk_calendar_header = None
        load.summary_widest_width = widest_width
        load.summary_total_feet = total_length
        load.summary_item_count = total_items
        load.summary_incomplete_checklist_tasks = incomplete_checklist_tasks

        # Generate Google Calendar URL for the load
        if cal_date and load.elk_calendar_header:
            try:
                load.google_calendar_url = build_google_calendar_event_link(
                    title=load.elk_calendar_header,
                    start=cal_date,
                    end=cal_date,
                    details=f"Load Details:\n{load.notes or 'No notes'}",
                    location="",
                    all_day=True,
                )
            except (ValueError, TypeError):
                load.google_calendar_url = None
        else:
            load.google_calendar_url = None

    context = {
        "ready_to_load": Shed.objects.filter(status__in=["toord", "ordd"])
        .exclude(po_shipping_link__received_quantity__gt=0)
        .prefetch_related("options"),
        "loaded_sheds": Shed.objects.filter(load__isnull=False).prefetch_related(
            "options"
        ),
        "truck_loads": truck_loads,
        "loads": truck_loads,  # back-compat if template uses 'loads'
        "years": TruckLoad.objects.values_list("year", flat=True)
        .distinct()
        .order_by("-year"),
        "active_year": (
            int(year_param) if (year_param and year_param.isdigit()) else None
        ),
        "scope": scope,
    }
    return render(request, "delivery/load_contents.html", context=context)


@login_required
def load_planning_dashboard(request):
    """
    Consolidated load planning dashboard.

    Shows all truck loads with pickup/arrival dates, assigned sheds,
    and warnings for missing pickup dates or validation failures.

    Supports ?scope= filtering:
        active    – loads not yet received (default)
        all       – every load in the planning window
        no_date   – loads missing a pickup date
        scheduled – loads with a pickup date but not yet received
        received  – loads that have been received
    """
    scope = normalize_load_planning_scope(request.GET.get("scope"))

    # A card refreshes itself after its dates are saved, even when the new dates
    # take it out of the current scope or window.
    card_id = request.GET.get("card", "")
    if card_id.isdecimal():
        shown = Q(pk=card_id)
    else:
        shown = load_planning_window_filter() & load_planning_scope_filter(scope)
    qs = (
        TruckLoad.objects.filter(shown)
        .order_by("-year", "-load_number")
        .prefetch_related(
            "shed_set",
            "shade_structures",
            "extra_load_items",
            "shed_shipment_parts",
        )
    )
    loads = list(qs)
    calendar_dates_by_load_id = _dashboard_delivery_dates()

    validator = LoadValidator()

    loads_with_meta = []
    total_no_date = 0
    total_scheduled = 0
    total_received = 0

    for index, load in enumerate(loads):
        warnings = []

        if not load.pickup_date:
            warnings.append({"level": "danger", "message": "Missing pickup date"})
            total_no_date += 1
        elif not load.received_date:
            total_scheduled += 1
        else:
            total_received += 1

        # Run load-length validation
        validation_failures = validator.validate_load(load)
        for failure in validation_failures:
            level = "warning" if failure.severity == "warning" else "danger"
            warnings.append({"level": level, "message": failure.message})

        # Gather assigned items for display
        sheds = list(load.shed_set.filter(contained_in_shed__isnull=True))
        structures = list(load.shade_structures.filter(contained_in_shed__isnull=True))
        extra_items = list(load.extra_load_items.all())
        load.pending_extras = [item for item in extra_items if item.outstanding]
        shed_parts = list(load.shed_shipment_parts.all())

        total_items = (
            len(sheds) + len(structures) + len(load.pending_extras) + len(shed_parts)
        )
        if total_items == 0:
            warnings.append(
                {"level": "warning", "message": "No items assigned to this load"}
            )

        # For received (historical) loads, warnings are no longer actionable.
        # Move them to historical_warnings so the dashboard hides them inline,
        # and they can be surfaced behind a modal on the detail/history view.
        is_received = bool(load.received_date)
        estimated_delivery_date = load.received_date or calendar_dates_by_load_id.get(
            load.id
        )
        if is_received:
            historical_warnings = warnings
            active_warnings = []
        else:
            historical_warnings = []
            active_warnings = warnings

        loads_with_meta.append(
            {
                "load": load,
                "sheds": sheds,
                "structures": structures,
                "extra_items": extra_items,
                "shed_parts": shed_parts,
                "warnings": active_warnings,
                "historical_warnings": historical_warnings,
                "is_received": is_received,
                "max_warning_level": (
                    "danger"
                    if any(w["level"] == "danger" for w in active_warnings)
                    else ("warning" if active_warnings else None)
                ),
                "dates_form": TruckLoadDatesForm(
                    instance=load, auto_id=f"id_load_{load.id}_%s"
                ),
                "total_items": total_items,
                "palette_class": f"load-palette-{index % LOAD_PALETTE_COUNT}",
                "estimated_delivery_date": estimated_delivery_date,
            }
        )

    # Summary counts across the visible planning window.
    all_loads_qs = TruckLoad.objects.filter(load_planning_window_filter())
    summary = {
        "total": all_loads_qs.count(),
        "active": all_loads_qs.filter(received_date__isnull=True).count(),
        "no_date": all_loads_qs.filter(pickup_date__isnull=True).count(),
        "scheduled": all_loads_qs.filter(
            pickup_date__isnull=False, received_date__isnull=True
        ).count(),
        "received": all_loads_qs.filter(
            pickup_date__isnull=False, received_date__isnull=False
        ).count(),
    }

    return render(
        request,
        "delivery/load_planning_dashboard.html",
        {
            "loads_with_meta": loads_with_meta,
            "scope": scope,
            "summary": summary,
            "next_load": "{}-{}".format(*next_load_key()),
            "title": "Load Planning Dashboard",
        },
    )


def open_loads():
    from django.db.models import F

    return TruckLoad.objects.filter(received_date__isnull=True).order_by(
        F("pickup_date").asc(nulls_last=True), "year", "load_number"
    )


def extra_history(load):
    from inventory.models import ExtraLoadItemActivity

    return ExtraLoadItemActivity.objects.filter(
        Q(previous_load=load) | Q(new_load=load)
    ).select_related("item", "actor")


@login_required
def extra_item_detail(request, item_id):
    item = get_object_or_404(ExtraLoadItem, pk=item_id)
    return render(
        request,
        "delivery/extra_item_detail.html",
        {
            "item": item,
            "history": item.activity.select_related("actor"),
            "planned_loads": open_loads(),
            "title": "",
        },
    )


@login_required
def extra_load_items_dashboard(request):
    """
    Dashboard focused on Extra Load Items with dates inherited from their load.
    """
    extra_items = list(
        ExtraLoadItem.objects.select_related(
            "load", "store", "manufacturer", "received_by"
        )
        .prefetch_related("contained_in_sheds")
        .order_by("name", "id")
    )
    planned_loads = open_loads()
    received_rows, cancelled_rows = [], []
    attention_count = 0
    unassigned_rows = []
    assigned_rows = []
    for item in extra_items:
        load = item.load
        row = {
            "item": item,
            "load": load,
            "pickup_date": load.pickup_date if load else None,
            "delivery_date": load.received_date if load else None,
            "contained_in": list(item.contained_in_sheds.all()),
        }
        if item.cancelled:
            cancelled_rows.append(row)
        elif item.is_received:
            received_rows.append(row)
        elif load:
            assigned_rows.append(row)
            if load.received_date:
                attention_count += 1
        else:
            unassigned_rows.append(row)

    assigned_rows.sort(
        key=lambda row: (
            -row["load"].year,
            -row["load"].load_number,
            row["item"].name,
            row["item"].id,
        )
    )

    return render(
        request,
        "delivery/extra_load_items_dashboard.html",
        {
            "received_rows": received_rows,
            "cancelled_rows": cancelled_rows,
            "attention_count": attention_count,
            "unassigned_rows": unassigned_rows,
            "assigned_rows": assigned_rows,
            "unassigned_count": len(unassigned_rows),
            "assigned_count": len(assigned_rows),
            "item_count": len(extra_items),
            "planned_loads": planned_loads,
            "title": "",
        },
    )


@login_required
@require_POST
def assign_extra_load_item(request, item_id):
    get_object_or_404(ExtraLoadItem, pk=item_id)
    return extra_item_action(request, item_id)


@login_required
@require_POST
def extra_item_action(request, item_id=None):
    action = request.POST.get("action", "move")
    destination = None
    try:
        if action == "move":
            destination = get_object_or_404(
                open_loads(), pk=int(request.POST["load_id"])
            )
        if item_id:
            ids, revisions = [item_id], None
            if "revision" in request.POST:
                revisions = {item_id: int(request.POST["revision"])}
        else:
            revisions = {}
            for entry in request.POST.getlist("items"):
                key, version = entry.split(":")
                revisions[int(key)] = int(version)
            ids = list(revisions)
        items = apply_action(
            ids,
            action,
            request.user,
            destination=destination,
            reason=request.POST.get("reason", "").strip(),
            revisions=revisions,
        )
    except (ValueError, KeyError, OverflowError):
        return JsonResponse({"error": "Choose valid items and a load."}, status=400)
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    labels = {
        "move": f"Assigned to {destination}",
        "receive": "Received",
        "reopen": "Receipt reversed",
        "cancel": "Cancelled",
        "restore": "Restored",
        "unassign": "Unassigned",
    }
    return JsonResponse(
        {
            "item_id": items[0].pk,
            "load_id": items[0].load_id,
            "load_label": str(items[0].load or ""),
            "message": f"{labels[action]} · {items[0].name if len(items) == 1 else str(len(items)) + ' items'}",
        }
    )


@login_required
def logistics_graph_dashboard(request):
    return render(
        request,
        "delivery/logistics_graph_dashboard.html",
        {
            "title": "Logistics Graph",
            "data_url": reverse("logistics_graph_data"),
            "map_layers_url": reverse("maplayers_active_layers"),
            "stores": available_logistics_stores(request.user),
        },
    )


@login_required
def logistics_graph_data(request):
    return JsonResponse(build_logistics_graph(request.user, request.GET))


@login_required
def load_planning_calendar_events(request):
    allowed_types = {"truck_load", "shed", "shade_structure"}
    selected_types = [t for t in request.GET.getlist("types") if t in allowed_types]
    include_all_types = not selected_types
    date_mode = request.GET.get("date_mode", "pickup")
    if date_mode not in {"pickup", "delivery"}:
        date_mode = "pickup"

    scope = normalize_load_planning_scope(request.GET.get("scope"))
    planning_window_filter = load_planning_window_filter()
    loads_for_calendar = list(
        TruckLoad.objects.filter(
            planning_window_filter,
            load_planning_scope_filter(scope),
            pickup_date__isnull=False,
        ).order_by("pickup_date", "year", "load_number")
    )
    load_ids_for_calendar = [load.id for load in loads_for_calendar]
    calendar_dates_by_load_id = assign_load_calendar_dates(loads_for_calendar)
    palette_by_load_id = {
        load.id: LOAD_CALENDAR_PALETTE[index % len(LOAD_CALENDAR_PALETTE)]
        for index, load in enumerate(loads_for_calendar)
    }
    default_load_palette = LOAD_CALENDAR_PALETTE[0]

    def delivery_date_for_load(load):
        if load.received_date:
            return load.received_date
        return calendar_dates_by_load_id.get(load.id)

    def planning_date_for_load(load):
        if date_mode == "delivery":
            return delivery_date_for_load(load)
        return load.pickup_date

    def palette_for_load(load):
        if not load:
            return default_load_palette
        return palette_by_load_id.get(load.id, default_load_palette)

    events = []

    if include_all_types or "truck_load" in selected_types:
        loads = loads_for_calendar
        for load in loads:
            event_date = planning_date_for_load(load)
            if not event_date:
                continue
            palette = palette_for_load(load)
            events.append(
                {
                    "id": f"truck-load-{load.id}",
                    "title": f"Truck Load #{load.load_number}",
                    "start": event_date.isoformat(),
                    "url": reverse("review_load", args=[load.id]),
                    "backgroundColor": palette["dark"],
                    "borderColor": palette["dark"],
                    "textColor": "#ffffff",
                    "extendedProps": {
                        "eventType": "truck_load",
                        "load": f"{load.year}-{load.load_number}",
                    },
                }
            )

    if include_all_types or "shed" in selected_types:
        shed_scope = Q(load_id__in=load_ids_for_calendar)
        if scope in {"active", "all"}:
            shed_scope |= Q(
                load__isnull=True,
                pickup_date__gte=load_planning_history_start(),
            )
        sheds = (
            Shed.objects.filter(
                shed_scope,
                contained_in_shed__isnull=True,
            )
            .select_related("load")
            .order_by("pickup_date", "serial", "id")
        )
        for shed in sheds:
            event_date = None
            if date_mode == "delivery" and shed.load:
                event_date = delivery_date_for_load(shed.load)
            if not event_date:
                event_date = shed.pickup_date or (
                    shed.load.pickup_date
                    if shed.load and shed.load.pickup_date
                    else None
                )
            if not event_date:
                continue
            palette = palette_for_load(shed.load)
            events.append(
                {
                    "id": f"shed-{shed.id}",
                    "title": f"Shed {shed.serial or shed.id}",
                    "start": event_date.isoformat(),
                    "url": reverse("edit_shed", args=[shed.id]),
                    "backgroundColor": palette["light"],
                    "borderColor": palette["border"],
                    "textColor": palette["text"],
                    "extendedProps": {
                        "eventType": "shed",
                        "load": (
                            f"{shed.load.year}-{shed.load.load_number}"
                            if shed.load
                            else ""
                        ),
                        "customer_code": shed.customer_code or "",
                        "notes": build_shed_calendar_details(shed, load=shed.load),
                    },
                }
            )

    if include_all_types or "shade_structure" in selected_types:
        structure_scope = Q(load_id__in=load_ids_for_calendar)
        if scope in {"active", "all"}:
            structure_scope |= Q(
                load__isnull=True,
                order_date__gte=load_planning_history_start(),
            )
        structures = (
            ShadeStructure.objects.filter(
                structure_scope,
                contained_in_shed__isnull=True,
            )
            .select_related("load")
            .order_by("order_date", "serial", "id")
        )
        for structure in structures:
            event_date = None
            if date_mode == "delivery" and structure.load:
                event_date = delivery_date_for_load(structure.load)
            if not event_date:
                event_date = structure.order_date or (
                    structure.load.pickup_date
                    if structure.load and structure.load.pickup_date
                    else None
                )
            if not event_date:
                continue
            palette = palette_for_load(structure.load)
            events.append(
                {
                    "id": f"shade-structure-{structure.id}",
                    "title": f"Shade {structure.serial or structure.id}",
                    "start": event_date.isoformat(),
                    "url": reverse("edit_shade_structure", args=[structure.id]),
                    "backgroundColor": palette["light"],
                    "borderColor": palette["border"],
                    "textColor": palette["text"],
                    "extendedProps": {
                        "eventType": "shade_structure",
                        "load": (
                            f"{structure.load.year}-{structure.load.load_number}"
                            if structure.load
                            else ""
                        ),
                        "customer_code": structure.customer_code or "",
                    },
                }
            )

    return JsonResponse({"events": events})


def next_load_key():
    """Year and number the next load of the current year would get."""
    year = timezone.now().year
    highest = TruckLoad.objects.filter(year=year).aggregate(Max("load_number"))
    return year, (highest["load_number__max"] or 0) + 1


@login_required
@require_POST
def create_next_load(request):
    """
    Create the next sequential TruckLoad for the current year.

    Determines the highest existing load_number for the current year and
    creates a new load at number + 1 (starting at 1 if none exist).
    The new load has no pickup date so the user can set it from the dashboard.
    The dashboard sends the load the user confirmed; if that is no longer the
    next one (a double click or a page left open), nothing is created.
    """
    year, number = next_load_key()
    expected = request.POST.get("expected_load")
    if expected and expected != f"{year}-{number}":
        messages.warning(
            request,
            f"No load was added. The next load is now {year}-{number}, "
            f"not {expected}. Check the list before adding another.",
        )
        return redirect("load_planning_dashboard")
    TruckLoad.objects.create(year=year, load_number=number)
    return redirect("load_planning_dashboard")
