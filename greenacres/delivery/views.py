# file: delivery/views.py
from decimal import Decimal

from delivery.services.load_planner import get_suggestions
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST
from inventory.models import Shed, TruckLoad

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


def load_list(request):
    """List TruckLoads with flexible filters.

    Requirement: Only show loads that HAVE a pickup date (hide loads without one).
    Default is *scheduled* (pickup set & not received).

    Supported params:
      - ?scope=scheduled|received|all (default: scheduled)
      - ?year=YYYY (optional)
    """
    scope = (request.GET.get("scope") or "scheduled").lower()
    year_param = request.GET.get("year")

    qs = TruckLoad.objects.all()

    # Optional year filter
    if year_param:
        try:
            qs = qs.filter(year=int(year_param))
        except (TypeError, ValueError):
            pass

    # Enforce pickup_date presence for *all* scopes on this page
    if scope == "received":
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=False)
    elif scope in ("open", "scheduled"):
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=True)
        scope = "scheduled"  # normalize
    elif scope == "all":
        qs = qs.filter(pickup_date__isnull=False)
    else:
        qs = qs.filter(pickup_date__isnull=False, received_date__isnull=True)
        scope = "scheduled"

    # Newest first
    loads = qs.order_by("-year", "-load_number")

    context = {
        "loads": loads,
        "truck_loads": loads,  # back-compat if templates expect this
        "years": TruckLoad.objects.values_list("year", flat=True)
        .distinct()
        .order_by("-year"),
        "active_year": (
            int(year_param) if (year_param and year_param.isdigit()) else None
        ),
        "scope": scope,
    }
    return render(request, "delivery/load_list.html", context)


def review_load(request, load_id):
    load = get_object_or_404(TruckLoad, id=load_id)

    assigned_sheds = Shed.objects.filter(load=load)
    unassigned_sheds = Shed.objects.filter(status="ordd", load__isnull=True)

    top_deck = []
    lower_deck = []
    undecided = []

    top_used = Decimal(0)
    lower_used = Decimal(0)

    # Track sheds that need deck assignment updates (for bulk update to avoid N+1)
    sheds_to_update = []

    for shed in assigned_sheds:
        margin = STANDARD_MARGIN + (NED_MARGIN if shed.NED else Decimal(0))
        effective_length = Decimal(shed.length) + margin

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
        },
    )


@require_POST
def reassign_shed(request, shed_id, deck):
    shed = get_object_or_404(Shed, pk=shed_id)
    if deck not in ["top", "lower", "unassigned"]:
        return HttpResponseBadRequest("Invalid deck")

    if deck == "unassigned":
        shed.planner_assigned_deck = None
        shed.load = None
    else:
        shed.planner_assigned_deck = deck
        referring_url = request.META.get("HTTP_REFERER", "")
        try:
            load_id = int(referring_url.strip("/").split("/")[-2])
            load = TruckLoad.objects.get(id=load_id)
            shed.load = load
        except Exception:
            return HttpResponseBadRequest("Could not determine load")

    shed.save()
    return HttpResponse("OK")
