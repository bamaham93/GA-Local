from inventory.models import Shed
from . import webtools_colab
import requests
from bs4 import BeautifulSoup
import json
from . import webtools_colab


def compare_shed_lists(web_list, inventory_list):
    inventory_list = list(inventory_list)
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
        if inv_shed.__str__() not in inventory_and_web_serial_list:
            inventory_list_only.append(inv_shed)

    for web_shed in web_list:
        if web_shed['serial'] not in inventory_and_web_serial_list:
            web_list_only.append(web_shed)

    return web_list_only, inventory_list_only, inventory_and_web


def get_website_listings():
    standard_listings = webtools_colab.run()
    clearance_listings = get_clearance_sheds()

    return {
        "standard": standard_listings,
        "clearance": clearance_listings,
    }


def get_clearance_sheds():
    url = "https://www.greenacresoutdoor.com/clearance/"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36'
    }

    response = requests.get(url, headers=headers)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    shed_cards = soup.select('li.product_cat-clearance-sheds')

    clearance_sheds = []

    for card in shed_cards:
        title_elem = card.select_one('h2.woocommerce-loop-product__title')
        sku_data = card.select_one('.gtm4wp_productdata')
        url_elem = card.select_one('a.woocommerce-LoopProduct-link')
        img_elem = card.select_one('img')

        if not (title_elem and sku_data and url_elem):
            continue

        product_data = json.loads(sku_data['data-gtm4wp_product_data'])
        sku = product_data.get('sku', '').strip()
        title = title_elem.get_text(strip=True)
        link = url_elem['href']
        image = img_elem['src'] if img_elem else None

        if "shed" not in title.lower():
            continue

        clearance_sheds.append({
            "title": title,
            "serial": sku,
            "url": link,
            "image": image,
            "is_clearance": True,
        })

    return clearance_sheds


def get_inventory():
    return Shed.objects.all().filter(status='inv')
