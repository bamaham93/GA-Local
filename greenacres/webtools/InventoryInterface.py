from inventory.models import Shed
from . import webtools_colab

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
