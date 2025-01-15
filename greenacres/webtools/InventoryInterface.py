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
    inventory_list_only = []
    inventory_and_web = []
    inventory_and_web_serial_list = []

    for web_shed in web_list:
        for inv_shed in inventory_list:
            if inv_shed.__str__() == web_shed['serial']:
                inventory_and_web.append(web_shed)
                inventory_and_web_serial_list.append(inv_shed.__str__())

    for inv_shed in inventory_list:
        if inv_shed.__str__() in inventory_and_web_serial_list:
            pass
        else:
            inventory_list_only.append(inv_shed)

    for web_shed in web_list:
        if web_shed['serial'] in inventory_and_web_serial_list:
            pass
        else:
            web_list_only.append(web_shed)


    return web_list_only, inventory_list_only, inventory_and_web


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
