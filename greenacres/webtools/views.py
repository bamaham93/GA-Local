from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from datetime import date

from .InventoryInterface import get_inventory, get_website_listings, compare_shed_lists
from .forms import FormatterForms


def get_date_today() -> str:
    today = date.today()
    return f"{today.month}/{today.day}/{today.year}"


@login_required
def webtools_index(request):
    website_data = get_website_listings()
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
        'web_only_sheds': web_only,
        'inventory_only_sheds': inventory_only,
        'inventory_and_web_sheds': inventory_and_web,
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
