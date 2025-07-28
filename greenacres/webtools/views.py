from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from datetime import date
from .InventoryInterface import get_inventory, get_website_listings, compare_shed_lists
from .forms import FormatterForms
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.contrib import messages
from django.core.cache import cache
from django.views.decorators.cache import cache_page


def get_date_today() -> str:
    today = date.today()
    return f"{today.month}/{today.day}/{today.year}"


@cache_page(60 * 30)  # Caches the entire view output for 5 minutes
@login_required
def webtools_index(request):
    # Get website listing (scraped) from cache
    website_data = cache.get('website_data')
    if not website_data:
        website_data = get_website_listings()  # Run scraper
        cache.set('website_data', website_data, timeout=60 * 5)  # Cache for 5 minutes

    inventory = get_inventory()

    # Standard listing comparison
    web_only, inventory_only, inventory_and_web = compare_shed_lists(
        web_list=website_data["standard"],
        inventory_list=inventory,
    )

    # Clearance comparison by serial
    clearance_and_inventory = []
    clearance_only = []
    inventory_serials = {shed.serial for shed in inventory}

    for shed in website_data["clearance"]:
        if shed["serial"] in inventory_serials:
            clearance_and_inventory.append(shed)
        else:
            clearance_only.append(shed)

    context = {
        'web_only': web_only,
        'inventory_only': inventory_only,
        'inventory_and_web': inventory_and_web,
        'clearance_matches': clearance_and_inventory,
        'clearance_unmatched': clearance_only,
    }

    return render(request, 'webtools/webtools_index.html', context)


@login_required
def calendar_formatter(request):
    context = {
        'form': FormatterForms(),
        'shed': {'customer': 'RICMAT', 'size': '10x16', 'style': 'PM'},
        'today': get_date_today(),
    }
    return render(request, 'webtools/calendar_formatter.html', context)


@login_required()
def calendar_formatter(request) -> render:
    """
    :param request:
    :return:
    """
    context = {'form': FormatterForms(),
               'shed': {'customer': 'RICMAT', 'size': '10x16', 'style': 'PM'},
               'today': get_date_today(),
               }
    return render(request, 'webtools/calendar_formatter.html', context=context)


@login_required()
def shed_calculations(request):
    """
    :param request:
    :return:

    Calculates linear, perimeter, and area for sheds.
    """
    context = {}
    return render(request, 'webtools/shed_calculations.html', context=context)
