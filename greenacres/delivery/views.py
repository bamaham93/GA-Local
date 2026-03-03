# file: delivery/views.py
from decimal import Decimal

from delivery.forms import TruckLoadDatesForm
from delivery.services.load_planner import get_suggestions
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from inventory.models import ExtraLoadItem, Shed, ShedShipmentPart, ShadeStructure, TruckLoad

# Constants
TOP_DECK_LENGTH = Decimal(10)
LOWER_DECK_LENGTH = Decimal(43)
STANDARD_MARGIN = Decimal("0.5")
NED_MARGIN = Decimal("0.25")


def index(request):
    context = {}
    return render(request, "delivery/index.html", context=context)


def make_load(request):
    context = {}
    return render(request, "delivery/make_load.html", context=context)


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


def review_load(request, load_id):
    load = get_object_or_404(TruckLoad, id=load_id)
    dates_form = TruckLoadDatesForm(instance=load)

    # Exclude items that are contained within other sheds from the main lists
    assigned_sheds = Shed.objects.filter(load=load, contained_in_shed__isnull=True).prefetch_related('contained_items', 'contained_shade_structures')
    assigned_shade_structures = ShadeStructure.objects.filter(load=load, contained_in_shed__isnull=True)
    assigned_extra_items = ExtraLoadItem.objects.filter(load=load).prefetch_related("contained_in_sheds")
    assigned_shed_parts = ShedShipmentPart.objects.filter(load=load).prefetch_related("contained_in_sheds", "shed")

    unassigned_sheds = Shed.objects.filter(status="ordd", load__isnull=True, contained_in_shed__isnull=True)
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

    # Get suggestions (only for sheds for now, as get_suggestions is shed-specific)
    suggested_sheds = get_suggestions(unassigned_sheds, top_used, lower_used)
    
    top_capacity_percent = min((top_used / TOP_DECK_LENGTH) * 100, Decimal(100))
    lower_capacity_percent = min((lower_used / LOWER_DECK_LENGTH) * 100, Decimal(100))
    top_over_capacity = top_used > TOP_DECK_LENGTH
    lower_over_capacity = lower_used > LOWER_DECK_LENGTH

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
            "top_capacity_percent": top_capacity_percent,
            "lower_capacity_percent": lower_capacity_percent,
            "top_over_capacity": top_over_capacity,
            "lower_over_capacity": lower_over_capacity,
            "suggested_sheds": suggested_sheds,
            "unassigned_sheds": unassigned_sheds,
            "unassigned_shade_structures": unassigned_shade_structures,
            "unassigned_extra_items": unassigned_extra_items,
            "unassigned_shed_parts": unassigned_shed_parts,
            "get_item_display_length": get_item_display_length,
            "get_item_serial": get_item_serial,
        },
    )


@require_POST
def reassign_shed(request, shed_id, deck):
    """Handle reassignment of sheds or shade structures to different decks."""
    from delivery.validators import LoadValidator
    from notifications.services import NotificationService
    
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
                shed.save()
            elif shade_structure:
                shade_structure.load = load
                shade_structure.save()
            
            # Validate the load after assignment
            validator = LoadValidator()
            failures = validator.validate_load(load)
            
            # Create notifications for any validation failures
            for failure in failures:
                NotificationService.create(
                    message=failure.message,
                    severity=failure.severity,
                    category="load_validation",
                    user=request.user,
                    context_object=load,
                )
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
