from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from datetime import date

from .InventoryInterface import get_inventory, get_website_listings, compare_shed_lists
from .forms import FormatterForms


def get_date_today() -> str:
    """
    :return:
    """
    today = date.today()
    return f"{today.month}/{today.day}/{today.year}"


@login_required
def webtools_index(request) -> render:
    """
    :param request:
    :return:
    """
    web_only, inventory_only, inventory_and_web = compare_shed_lists(web_list=get_website_listings(),
                                                                     inventory_list=get_inventory())
    context = {
        'web_only_sheds': web_only,
        'inventory_only_sheds': inventory_only,
        'inventory_and_web_sheds': inventory_and_web,
    }

    return render(request, 'webtools/webtools_index.html', context=context)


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
