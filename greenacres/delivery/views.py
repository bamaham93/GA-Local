from inventory.models import TruckLoad, Shed
from delivery.services.load_planner import get_suggestions
from django.shortcuts import render, get_object_or_404
from django.views.decorators.http import require_POST
from django.http import HttpResponse, HttpResponseBadRequest
from decimal import Decimal
from django.db.models import Q

# Constants
TOP_DECK_LENGTH = Decimal(10)
LOWER_DECK_LENGTH = Decimal(43)
STANDARD_MARGIN = Decimal('0.5')
NED_MARGIN = Decimal('0.25')

# Create your views here.
def index(request):
    context = {}
    return render(request, 'delivery/index.html', context=context)

def make_load(request):
    context = {}
    return render(request, 'delivery/make_load.html', context=context)

def load_list(request):
    loads = (
        TruckLoad.objects
        .filter(pickup_date__isnull=False)
        .order_by('year', 'load_number')
    )
    return render(request, 'delivery/load_list.html', {'loads': loads})

def review_load(request, load_id):
    load = get_object_or_404(TruckLoad, id=load_id)

    assigned_sheds = Shed.objects.filter(load=load)
    unassigned_sheds = Shed.objects.filter(status='ordd', load__isnull=True)

    top_deck = []
    lower_deck = []
    undecided = []

    top_used = Decimal(0)
    lower_used = Decimal(0)

    for shed in assigned_sheds:
        margin = STANDARD_MARGIN + (NED_MARGIN if shed.NED else Decimal(0))
        effective_length = Decimal(shed.length) + margin

        if shed.planner_assigned_deck == 'top':
            top_deck.append(shed)
            top_used += effective_length
        elif shed.planner_assigned_deck == 'lower':
            lower_deck.append(shed)
            lower_used += effective_length
        else:
            # Auto assign to deck if not manually assigned
            if effective_length + top_used <= TOP_DECK_LENGTH:
                shed.planner_assigned_deck = 'top'
                shed.save()
                top_deck.append(shed)
                top_used += effective_length
            elif effective_length + lower_used <= LOWER_DECK_LENGTH:
                shed.planner_assigned_deck = 'lower'
                shed.save()
                lower_deck.append(shed)
                lower_used += effective_length
            else:
                undecided.append(shed)

    suggested_sheds = get_suggestions(unassigned_sheds, top_used, lower_used)

    return render(request, "delivery/review_load.html", {
        "load": load,
        "top_deck": top_deck,
        "lower_deck": lower_deck,
        "undecided_sheds": undecided,
        "top_used": top_used,
        "lower_used": lower_used,
        "suggested_sheds": suggested_sheds,
        "unassigned_sheds": unassigned_sheds,
    })

@require_POST
def reassign_shed(request, serial, deck):
    shed = get_object_or_404(Shed, serial=serial)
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
