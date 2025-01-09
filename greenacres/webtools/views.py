from django.shortcuts import render
from . import webtools_colab
from .InventoryInterface import get_inventory, get_website_listings



def webtools_index(request):
    """
    :param request:
    :return:
    """
    context = {
        # 'shed_list': webtools_colab.run()
        'shed_list': get_website_listings(),
        'sheds_in_inventory': get_inventory(),
        }
    return render(request, 'webtools/webtools_index.html', context=context)

def calendar_formatter(request):
    """
    :param request:
    :return:
    """
    return render(request, 'webtools/calendar_formatter', context=context)
