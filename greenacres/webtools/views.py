from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .InventoryInterface import get_inventory, get_website_listings, compare_shed_lists


@login_required
def webtools_index(request) -> render:
    """
    :param request:
    :return:
    """
    web_only, inventory_only, inventory_and_web = compare_shed_lists(web_list=get_website_listings(),
                                                                     inventory_list=get_inventory())
    context = {
        # 'shed_list': webtools_colab.run()
        # 'shed_list': get_website_listings(),
        'web_only_sheds': web_only,
        'inventory_only_sheds': inventory_only,
        'inventory_and_web_sheds': inventory_and_web,
        # 'sheds_in_inventory': get_inventory(),
    }
    # print(context['shed_list'])
    # print(context['sheds_in_inventory'])
    # shed_lists = compare_shed_lists(web_list=context['shed_list'], inventory_list=context['sheds_in_inventory'])
    # context['shed_lists'] = shed_lists
    return render(request, 'webtools/webtools_index.html', context=context)


@login_required()
def calendar_formatter(request) -> render:
    """
    :param request:
    :return:
    """
    context = {}
    return render(request, 'webtools/calendar_formatter.html', context=context)
