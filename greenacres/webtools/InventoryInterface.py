from inventory.models import Shed
from . import webtools_colab


def compare_shed_lists(web_list, inventory_list):
    """
    :param web_list:
    :param inventory_list:
    :return:
    """
    inventory_list = list(inventory_list)
    # print(inventory_list)

    web_list_only = []
    inventory_only = []
    inventory_and_web = []

    for shed in web_list:
        # print('Web list: ' + shed['serial'])
        for inv_shed in inventory_list:
            if shed['serial'] == inv_shed.__str__():
                if shed in inventory_list:
                    pass
                else:
                    inventory_and_web.append(inv_shed)
            else:
                if shed in web_list_only:
                    pass
                else:
                    web_list_only.append(shed)

    for shed in inventory_list:
        if shed in inventory_and_web:
            pass
        else:
            inventory_only.append(shed)

    shed_lists = {'web_list': web_list_only, 'inventory_only': inventory_only, 'inventory_and_web': inventory_and_web.sort()}
    return web_list_only, inventory_only, inventory_and_web


def get_website_listings():
    """
    :return:
    """
    web_listings = webtools_colab.run()
    return web_listings


def get_inventory():
    """
    """
    sheds_in_inventory = Shed.objects.all().filter(status='inv')
    return sheds_in_inventory
