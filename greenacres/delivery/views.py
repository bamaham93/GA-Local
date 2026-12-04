# file: delivery/views.py
import json
from decimal import Decimal

from delivery.forms import TruckLoadCreateForm, TruckLoadDatesForm
from delivery.services.load_lifecycle import validate_assignment
from delivery.services.load_recommendations import generate_load_recommendations
from delivery.validators import LoadValidator
from django.contrib.auth.decorators import login_required
from django.db.models import Max
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
from inventory.models import ExtraLoadItem, Shed, ShedShipmentPart, ShadeStructure, TruckLoad

# Constants
TOP_DECK_LENGTH = Decimal(10)
TOP_DECK_OVERHANG_MAX = Decimal(16)  # Max total length allowed on top deck (with overhang)
LOWER_DECK_LENGTH = Decimal(43)
TRAILER_LENGTH = TOP_DECK_LENGTH + LOWER_DECK_LENGTH  # 53 ft total
STANDARD_MARGIN = Decimal("0.5")
NED_MARGIN = Decimal("0.25")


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
        result = TruckLoad.objects.filter(year=current_year).aggregate(Max("load_number"))
        next_number = (result["load_number__max"] or 0) + 1
        form = TruckLoadCreateForm(initial={"year": current_year, "load_number": next_number})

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
            length = Decimal(item.kit_length)
        else:
            length = Decimal(item.length)
        margin = STANDARD_MARGIN + (NED_MARGIN if item.NED else Decimal(0))
        return length + margin
    elif isinstance(item, ShadeStructure):
        # Use kit dimensions if available, otherwise use structure dimensions
        if item.kit and item.kit_length:
            length = Decimal(item.kit_length)
        else:
            length = Decimal(item.length)
        return length + STANDARD_MARGIN
    elif isinstance(item, (ExtraLoadItem, ShedShipmentPart)):
        if not item.length:
            return Decimal(0)
        return Decimal(item.length) + STANDARD_MARGIN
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


def get_item_type(item):
    """Determine the type of item for visualization."""
    if isinstance(item, Shed):
        return "shed"
    elif isinstance(item, ShadeStructure):
        return "shade_structure"
    elif isinstance(item, ExtraLoadItem):
        return "extra_item"
    elif isinstance(item, ShedShipmentPart):
        return "shed_part"
    return "unknown"


def build_trailer_data(top_deck_items, lower_deck_items):
    """Build JSON data structure for 3D trailer visualization."""
    items = []

    # Process top deck items
    for item in top_deck_items:
        items.append({
            "id": str(item.id),
            "serial": get_item_serial(item),
            "length": float(get_item_effective_length(item)),
            "type": get_item_type(item),
            "deck": "top",
        })

    # Process lower deck items
    for item in lower_deck_items:
        items.append({
            "id": str(item.id),
            "serial": get_item_serial(item),
            "length": float(get_item_effective_length(item)),
            "type": get_item_type(item),
            "deck": "lower",
        })

    return json.dumps({
        "items": items,
        "trailer": {
            "lowerDeckLength": 43,
            "topDeckLength": 10,
            "totalLength": 53,
            "lowerDeckHeight": 34,  # inches
            "topDeckHeight": 54,    # inches
            "stepLocation": 10,     # feet from front
            "trailerWidth": 8.5,
        },
    })


def review_load(request, load_id):
    load = get_object_or_404(TruckLoad, id=load_id)
    dates_form = TruckLoadDatesForm(instance=load)

    # Build validation warnings for the modal on the detail page.
    validator = LoadValidator()
    results = validator.validate_load(load)
    validation_warnings = [
        {"level": "warning" if r.severity == "warning" else "danger", "message": r.message}
        for r in results
    ]

    # Exclude items that are contained within other sheds from the main lists
    assigned_sheds = Shed.objects.filter(load=load, contained_in_shed__isnull=True).prefetch_related('contained_items', 'contained_shade_structures')
    assigned_shade_structures = ShadeStructure.objects.filter(load=load, contained_in_shed__isnull=True)
    assigned_extra_items = ExtraLoadItem.objects.filter(load=load).prefetch_related("contained_in_sheds")
    assigned_shed_parts = ShedShipmentPart.objects.filter(load=load).prefetch_related("contained_in_sheds", "shed")

    unassigned_sheds = Shed.objects.filter(
        status="ordd",
        load__isnull=True,
        contained_in_shed__isnull=True,
    ).prefetch_related("options", "option_links__option")
    # Note: ShadeStructure doesn't have a status field, so we just check for no load
    unassigned_shade_structures = ShadeStructure.objects.filter(load__isnull=True, contained_in_shed__isnull=True)
    unassigned_extra_items = ExtraLoadItem.objects.filter(load__isnull=True)
    unassigned_shed_parts = ShedShipmentPart.objects.filter(load__isnull=True)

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
            if effective_length + top_used <= TOP_DECK_LENGTH:
                shed.planner_assigned_deck = "top"
                top_deck.append(shed)
                top_used += effective_length
                sheds_to_update.append(shed)
            elif effective_length + lower_used <= LOWER_DECK_LENGTH:
                shed.planner_assigned_deck = "lower"
                lower_deck.append(shed)
                lower_used += effective_length
                sheds_to_update.append(shed)
            else:
                undecided.append(shed)

    # Bulk update all sheds that were auto-assigned
    if sheds_to_update:
        Shed.objects.bulk_update(sheds_to_update, ["planner_assigned_deck"])

    # Process assigned shade structures (they don't have planner_assigned_deck, so auto-assign)
    for structure in assigned_shade_structures:
        effective_length = get_item_effective_length(structure)
        # Auto-assign based on available space
        if effective_length + top_used <= TOP_DECK_LENGTH:
            top_deck.append(structure)
            top_used += effective_length
        elif effective_length + lower_used <= LOWER_DECK_LENGTH:
            lower_deck.append(structure)
            lower_used += effective_length
        else:
            undecided.append(structure)

    # Process assigned extra/partial cargo
    for extra_item in assigned_extra_items:
        if extra_item.on_deck:
            effective_length = get_item_effective_length(extra_item)
            if effective_length + top_used <= TOP_DECK_LENGTH:
                top_deck.append(extra_item)
                top_used += effective_length
            elif effective_length + lower_used <= LOWER_DECK_LENGTH:
                lower_deck.append(extra_item)
                lower_used += effective_length
            else:
                undecided.append(extra_item)

    for shed_part in assigned_shed_parts:
        if shed_part.on_deck:
            effective_length = get_item_effective_length(shed_part)
            if effective_length + top_used <= TOP_DECK_LENGTH:
                top_deck.append(shed_part)
                top_used += effective_length
            elif effective_length + lower_used <= LOWER_DECK_LENGTH:
                lower_deck.append(shed_part)
                lower_used += effective_length
            else:
                undecided.append(shed_part)

    top_capacity_percent = min((top_used / TOP_DECK_LENGTH) * 100, Decimal(100))
    top_overhang_warning = top_used > TOP_DECK_LENGTH
    top_overhang_critical = top_used > TOP_DECK_OVERHANG_MAX

    # Any top-deck overhang physically encroaches on the lower deck space
    top_overflow = max(Decimal(0), top_used - TOP_DECK_LENGTH)
    effective_lower_used = lower_used + top_overflow
    lower_capacity_percent = min((effective_lower_used / LOWER_DECK_LENGTH) * 100, Decimal(100))
    lower_over_capacity = effective_lower_used > LOWER_DECK_LENGTH

    recommendation_batch = generate_load_recommendations(load, user=request.user)
    recommendation_items = recommendation_batch.items.select_related("shed")
    recommended_sheds = recommendation_items.filter(recommended=True)
    suggested_sheds = Shed.objects.filter(
        id__in=recommended_sheds.values_list("shed_id", flat=True)
    )
    not_recommended_sheds = (
        recommendation_items.filter(recommended=False)
        if recommendation_batch.scoring_snapshot.get("show_rejected_candidates")
        else []
    )

    total_used = top_used + lower_used
    total_capacity_percent = min((total_used / TRAILER_LENGTH) * 100, Decimal(100))
    total_over_capacity = total_used > TRAILER_LENGTH

    # Build 3D trailer visualization data
    trailer_data = build_trailer_data(top_deck, lower_deck)

    return render(
        request,
        "delivery/review_load.html",
        {
            "load": load,
            "dates_form": dates_form,
            "top_deck": top_deck,
            "lower_deck": lower_deck,
            "undecided_sheds": undecided,
            "top_used": top_used,
            "lower_used": lower_used,
            "effective_lower_used": effective_lower_used,
            "top_capacity_percent": top_capacity_percent,
            "lower_capacity_percent": lower_capacity_percent,
            "top_overhang_warning": top_overhang_warning,
            "top_overhang_critical": top_overhang_critical,
            "lower_over_capacity": lower_over_capacity,
            "total_used": total_used,
            "total_capacity_percent": total_capacity_percent,
            "total_over_capacity": total_over_capacity,
            "recommendation_batch": recommendation_batch,
            "recommended_sheds": recommended_sheds,
            "suggested_sheds": suggested_sheds,
            "not_recommended_sheds": not_recommended_sheds,
            "unassigned_sheds": unassigned_sheds,
            "unassigned_shade_structures": unassigned_shade_structures,
            "unassigned_extra_items": unassigned_extra_items,
            "unassigned_shed_parts": unassigned_shed_parts,
            "get_item_display_length": get_item_display_length,
            "get_item_serial": get_item_serial,
            "validation_warnings": validation_warnings,
            "trailer_data": trailer_data,
        },
    )


@require_POST
def reassign_shed(request, shed_id, deck):
    """Handle reassignment of sheds or shade structures to different decks."""
    # Try to get shed first, then shade structure
    shed = None
    shade_structure = None

    try:
        shed = Shed.objects.get(pk=shed_id)
    except Shed.DoesNotExist:
        try:
            shade_structure = ShadeStructure.objects.get(pk=shed_id)
        except ShadeStructure.DoesNotExist:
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


@require_POST
def update_load_dates(request, load_id):
    from django.contrib import messages

    load = get_object_or_404(TruckLoad, id=load_id)
    form = TruckLoadDatesForm(request.POST, instance=load)
    if form.is_valid():
        form.save()
    else:
        for error in form.non_field_errors():
            messages.error(request, error)
        for field in form:
            for error in field.errors:
                messages.error(request, f"{field.label}: {error}")
    return redirect("review_load", load_id=load_id)


@login_required
def load_planning_dashboard(request):
    """
    Consolidated load planning dashboard.

    Shows all truck loads with pickup/arrival dates, assigned sheds,
    and warnings for missing pickup dates or validation failures.

    Supports ?scope= filtering:
        all       – every load (default)
        no_date   – loads missing a pickup date
        scheduled – loads with a pickup date but not yet received
        received  – loads that have been received
    """
    scope = (request.GET.get("scope") or "all").lower()
    if scope not in ("all", "no_date", "scheduled", "received"):
        scope = "all"

    qs = TruckLoad.objects.order_by("-year", "-load_number").prefetch_related(
        "shed_set",
        "shade_structures",
        "extra_load_items",
        "shed_shipment_parts",
    )

    if scope == "no_date":
        qs = qs.filter(pickup_date__isnull=True)
    elif scope == "scheduled":
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=True)
    elif scope == "received":
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=False)
    # "all" keeps the full queryset

    validator = LoadValidator()

    loads_with_meta = []
    total_no_date = 0
    total_scheduled = 0
    total_received = 0

    for load in qs:
        warnings = []

        if not load.pickup_date:
            warnings.append(
                {"level": "danger", "message": "Missing pickup date"}
            )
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
        shed_parts = list(load.shed_shipment_parts.all())

        total_items = len(sheds) + len(structures) + len(extra_items) + len(shed_parts)
        if total_items == 0:
            warnings.append(
                {"level": "warning", "message": "No items assigned to this load"}
            )

        # For received (historical) loads, warnings are no longer actionable.
        # Move them to historical_warnings so the dashboard hides them inline,
        # and they can be surfaced behind a modal on the detail/history view.
        is_received = bool(load.received_date)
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
            }
        )

    # Summary counts across ALL loads (for the stats bar)
    all_loads_qs = TruckLoad.objects.all()
    summary = {
        "total": all_loads_qs.count(),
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
            "title": "Load Planning Dashboard",
        },
    )


@login_required
def load_planning_calendar_events(request):
    allowed_types = {"truck_load", "shed", "shade_structure"}
    selected_types = [t for t in request.GET.getlist("types") if t in allowed_types]
    include_all_types = not selected_types

    events = []

    if include_all_types or "truck_load" in selected_types:
        loads = TruckLoad.objects.filter(pickup_date__isnull=False).order_by(
            "pickup_date", "year", "load_number"
        )
        for load in loads:
            events.append(
                {
                    "id": f"truck-load-{load.id}",
                    "title": f"Truck Load #{load.load_number}",
                    "start": load.pickup_date.isoformat(),
                    "url": reverse("review_load", args=[load.id]),
                    "backgroundColor": "#2563eb",
                    "borderColor": "#2563eb",
                    "extendedProps": {
                        "eventType": "truck_load",
                        "load": f"{load.year}-{load.load_number}",
                    },
                }
            )

    if include_all_types or "shed" in selected_types:
        sheds = (
            Shed.objects.filter(contained_in_shed__isnull=True)
            .select_related("load")
            .order_by("pickup_date", "serial", "id")
        )
        for shed in sheds:
            event_date = shed.pickup_date or (
                shed.load.pickup_date if shed.load and shed.load.pickup_date else None
            )
            if not event_date:
                continue
            events.append(
                {
                    "id": f"shed-{shed.id}",
                    "title": f"Shed {shed.serial or shed.id}",
                    "start": event_date.isoformat(),
                    "url": reverse("edit_shed", args=[shed.id]),
                    "backgroundColor": "#16a34a",
                    "borderColor": "#16a34a",
                    "extendedProps": {
                        "eventType": "shed",
                        "customer_code": shed.customer_code or "",
                    },
                }
            )

    if include_all_types or "shade_structure" in selected_types:
        structures = (
            ShadeStructure.objects.filter(contained_in_shed__isnull=True)
            .select_related("load")
            .order_by("order_date", "serial", "id")
        )
        for structure in structures:
            event_date = structure.order_date or (
                structure.load.pickup_date
                if structure.load and structure.load.pickup_date
                else None
            )
            if not event_date:
                continue
            events.append(
                {
                    "id": f"shade-structure-{structure.id}",
                    "title": f"Shade {structure.serial or structure.id}",
                    "start": event_date.isoformat(),
                    "url": reverse("edit_shade_structure", args=[structure.id]),
                    "backgroundColor": "#f97316",
                    "borderColor": "#f97316",
                    "extendedProps": {
                        "eventType": "shade_structure",
                        "customer_code": structure.customer_code or "",
                    },
                }
            )

    return JsonResponse({"events": events})


@login_required
@require_POST
def create_next_load(request):
    """
    Create the next sequential TruckLoad for the current year.

    Determines the highest existing load_number for the current year and
    creates a new load at number + 1 (starting at 1 if none exist).
    The new load has no pickup date so the user can set it from the dashboard.
    """
    current_year = timezone.now().year
    result = TruckLoad.objects.filter(year=current_year).aggregate(Max("load_number"))
    next_number = (result["load_number__max"] or 0) + 1
    TruckLoad.objects.create(year=current_year, load_number=next_number)
    return redirect("load_planning_dashboard")
